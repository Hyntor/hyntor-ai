"""The two ways into the tutor: the hand-off to the 1:1 chat, and the class room.

The 1:1 tutor runs as its own Streamlit service, so Django does not render that chat. It checks that
the visitor is signed in, mints a short-lived signed token saying who they are, and sends the browser
on with it. See tutor_chat/handoff.py for the token format.

The class room (ADR-0014) is rendered here instead. A room is shared by a whole class, so it has to
be stored, and it has to be where the enrollment rows and the course materials already are - which
is this service, not the Streamlit one.
"""

import logging
from urllib.parse import quote

from django.conf import settings
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods

from courses.models import Enrollment
from courses.terms import current_term, term_label
from tutor import rooms
from tutor.forms import RoomMessageForm
from tutor.models import CourseRoom
from tutor_chat import claude
from tutor_chat.handoff import make_token
from tutor_chat.limits import MAX_MESSAGE_LENGTH

log = logging.getLogger(__name__)


def tutor_chat(request: HttpRequest) -> HttpResponse:
    """Open the tutor with no course attached.

    Checks sign-in, then that the email address is confirmed - every reply costs AI quota, so a
    self-registered account that has proved nothing does not get in. Then mints a short-lived
    signed token and sends the browser to the Streamlit service.
    """
    # Signing in is the whole point of the hand-off: an anonymous visitor gets no token.
    if not request.user:
        return redirect("login")

    # Signed in is not enough. Anyone can create an account at a registered domain, and nothing has
    # checked that they can read mail at that address. Every reply here spends the team's AI quota,
    # so the tutor is the one place that requires a verified address (T6, N9). The rest of the site
    # stays open to unverified accounts.
    if not request.user.is_verified:
        return render(request, "tutor/verification_required.html", status=403)

    # No tutor service configured (local development, or before the second service is deployed).
    # Say so plainly rather than redirecting to an empty address (G6).
    if not settings.TUTOR_CHAT_URL:
        return render(request, "tutor/not_configured.html", status=503)

    # Makes a signed token with the user's id, email and display name, then redirects to the tutor
    # chat URL with the token as a query parameter.
    token = make_token(
        settings.HANDOFF_SECRET,
        user_id=request.user.pk,
        email=request.user.email,
        display_name=request.user.display_name,
    )
    return redirect(f"{settings.TUTOR_CHAT_URL}?t={quote(token)}")


@require_http_methods(["GET"])
def course_tutor(request: HttpRequest, course_id: int) -> HttpResponse:
    """Open the tutor for one course.

    Same hand-off as tutor_chat, with the course added to the signed token. A teammate is building
    the per-course tutor pages on the Streamlit side; this view is the seam they read `course_id`
    and `course_code` from, and it guarantees the person is actually enrolled before issuing one.
    """
    if not request.user:
        return redirect("login")
    if not request.user.is_verified:
        return render(request, "tutor/verification_required.html", status=403)

    # Enrolled this term, at this university. A guessed id gets a 404, not a token.
    enrollment = get_object_or_404(
        Enrollment.objects.select_related("course"),
        user=request.user,
        course_id=course_id,
        course__university=request.user.university,
        term=current_term(),
    )

    if not settings.TUTOR_CHAT_URL:
        return render(request, "tutor/not_configured.html", status=503)

    token = make_token(
        settings.HANDOFF_SECRET,
        user_id=request.user.pk,
        email=request.user.email,
        display_name=request.user.display_name,
        course_id=enrollment.course.pk,
        course_code=enrollment.course.code,
    )
    return redirect(f"{settings.TUTOR_CHAT_URL}?t={quote(token)}")


def room_for_request(request: HttpRequest, course_id: int) -> CourseRoom:
    """This term's room for a course the caller is enrolled in, or 404.

    The enrollment filter is the access control, and it is deliberately stricter than the library's
    (courses/views.py `member_course`, which accepts any term). The library is a shared archive that
    outlives the semester (G2); a room is a conversation between the people taking the course *now*,
    so being enrolled this term is what gets you in. A guessed course id gets a 404, not a room.

    Shared by the page, its form and the JSON it polls, so all three agree on who may read a room.
    """
    enrollment = get_object_or_404(
        Enrollment.objects.select_related("course"),
        user=request.user,
        course_id=course_id,
        course__university=request.user.university,
        term=current_term(),
    )
    return rooms.room_for(enrollment.course, current_term())


def render_room(request: HttpRequest, room: CourseRoom, *, error="", draft="", status=200):
    """The room page. Also used to show a failed send in place, with the message still in the box."""
    history = rooms.messages_in(room)
    return render(
        request,
        "tutor/room.html",
        {
            "course": room.course,
            "room": room,
            "messages": history,
            "last_ordinal": history[-1].ordinal if history else 0,
            "term": term_label(room.term),
            "mention": rooms.TUTOR_MENTION,
            "max_length": MAX_MESSAGE_LENGTH,
            "error": error,
            "draft": draft,
        },
        status=status,
    )


@require_http_methods(["GET"])
def course_room(request: HttpRequest, course_id: int) -> HttpResponse:
    """The class room for one course this term (ADR-0014).

    No email-verification check to read it: watching a conversation spends no AI quota. Sending a
    message that calls the tutor in does, and that is where the check lives (`send_room_message`).
    """
    if not request.user:
        return redirect("login")
    return render_room(request, room_for_request(request, course_id))


@csrf_protect
@require_http_methods(["GET", "POST"])
def send_room_message(request: HttpRequest, course_id: int) -> HttpResponse:
    """Post one message to the room, and get the tutor's reply if it was addressed.

    A GET here - a refresh, a bookmark, a copied link - goes back to the room rather than to a 405,
    the same courtesy the library's upload URL gives (courses/views.py).
    """
    if not request.user:
        return redirect("login")
    if request.method == "GET":
        return redirect("course-room", course_id=course_id)

    room = room_for_request(request, course_id)
    form = RoomMessageForm(request.POST)
    if not form.is_valid():
        return render_room(
            request,
            room,
            error=f"A message cannot be empty, and must be under {MAX_MESSAGE_LENGTH} characters.",
            draft=request.POST.get("text", ""),
            status=400,
        )

    text = form.cleaned_data["text"]

    # Signed in is not enough to call the tutor in. Anyone can create an account at a registered
    # domain, and every reply spends the team's quota (T6, N9) - the same rule the 1:1 tutor has.
    # Talking to classmates is free, so an unverified account can still do that.
    if rooms.addresses_tutor(text) and not request.user.is_verified:
        return render_room(
            request,
            room,
            error="Confirm your email address before calling the tutor in. You can still talk to your class.",
            draft=text,
            status=403,
        )

    try:
        rooms.post(room, request.user, text)
    except claude.Declined:
        # The message is already posted; only the reply is missing. Say which, so the room does not
        # look broken.
        return render_room(
            request, room, error="The tutor would not answer that one. Try asking it differently."
        )
    except Exception as exc:  # noqa: BLE001 - a room must not 500 because the provider had a moment
        log.exception("The tutor failed to reply in room %s", room.pk)
        return render_room(
            request,
            room,
            error=f"Your message was posted, but the tutor could not be reached "
            f"({type(exc).__name__}). Call it again when you are ready.",
        )

    # Redirect after POST, so a refresh does not send the message twice.
    return redirect(f"{reverse('course-room', args=[course_id])}#end")
