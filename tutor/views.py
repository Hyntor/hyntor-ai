"""The tutor: a student's own conversations with the AI, and the class room.

Both are rendered here, by Django. The tutor used to be a separate Streamlit service reached
through a signed hand-off token; ADR-0015 ended that. The reason was not tidiness: the tiered tutor
(TUT-3) lived behind this app's session API and nothing called it, while the page students actually
opened kept its conversation in Streamlit's session state and asked for hints with a prompt - the
one thing tutor/tiers.py says cannot be trusted to hold a line.

So these pages drive `services.send_message`, which is where the tier is decided from the stored
rows. What a student sees and what the rules say are now the same code path.

Every view checks the same three things in the same order: signed in, enrolled this term, and - for
anything that spends AI quota - a confirmed email address (T6, N9).
"""

import logging

from django.core.exceptions import PermissionDenied
from django.http import HttpRequest, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_http_methods

from courses.models import Enrollment
from courses.terms import current_term, term_label
from tutor import provider, rooms, services
from tutor.forms import RoomMessageForm, StartConversationForm, TutorMessageForm
from tutor.models import CourseRoom, TutorMode, TutorSession
from tutor.tiers import MAX_TIER_SERVED, TIER_LABELS
from tutor_chat import claude
from tutor_chat.limits import MAX_MESSAGE_LENGTH

log = logging.getLogger(__name__)


def enrolled_course(request: HttpRequest, course_id: int):
    """The course this student is taking **this term**, or 404.

    The filter is the access control: a guessed id, another university's course, or a course the
    caller took in an earlier term all come back as 404 rather than as somebody else's tutor.
    """
    enrollment = get_object_or_404(
        Enrollment.objects.select_related("course"),
        user=request.user,
        course_id=course_id,
        course__university=request.user.university,
        term=current_term(),
    )
    return enrollment.course


def needs_confirmed_email(request: HttpRequest) -> HttpResponse | None:
    """The page to show instead, when this account has not confirmed its address.

    Signed in is not enough to spend AI quota. Anyone can create an account at a registered domain,
    and nothing has checked that they can read mail there (T6, N9). Returns None when they may pass.
    """
    if request.user.is_verified:
        return None
    return render(request, "tutor/verification_required.html", status=403)


# --------------------------------------------------------------------------- a student's own tutor


@require_http_methods(["GET"])
def course_tutor(request: HttpRequest, course_id: int) -> HttpResponse:
    """The student's conversations for one course, and the form that starts another (TUT-2)."""
    if not request.user:
        return redirect("login")

    course = enrolled_course(request, course_id)
    if refusal := needs_confirmed_email(request):
        return refusal

    sessions = (
        TutorSession.objects.filter(student=request.user, course=course)
        .order_by("-last_activity_at", "-pk")
        .prefetch_related("messages")
    )

    return render(
        request,
        "tutor/course.html",
        {
            "course": course,
            "sessions": sessions,
            "term": term_label(current_term()),
            "configured": claude.is_configured(),
            "modes": TutorMode.choices,
        },
    )


@csrf_protect
@require_http_methods(["POST"])
def start_conversation(request: HttpRequest, course_id: int) -> HttpResponse:
    """Open a conversation in concept or assignment mode. The mode cannot change afterwards."""
    if not request.user:
        return redirect("login")

    course = enrolled_course(request, course_id)
    if refusal := needs_confirmed_email(request):
        return refusal

    form = StartConversationForm(request.POST)
    if not form.is_valid():
        return redirect("course-tutor", course_id=course.pk)

    session = services.start_session(request.user, course.pk, form.cleaned_data["mode"])
    return redirect("tutor-conversation", course_id=course.pk, session_id=session.pk)


def render_conversation(request: HttpRequest, session: TutorSession, *, error="", draft="", status=200):
    """One conversation. Also used to show a failed send in place, with the message kept."""
    messages = list(session.messages.order_by("ordinal").prefetch_related("citations__chunk__material"))

    # The badge's words, attached here rather than looked up in the template: Django's template
    # language cannot index a dict by a variable key, and a one-line loop beats a custom filter.
    for message in messages:
        message.tier_label = TIER_LABELS.get(message.hint_tier, "")

    return render(
        request,
        "tutor/conversation.html",
        {
            "course": session.course,
            "session": session,
            "messages": messages,
            "assignment_mode": session.mode == TutorMode.ASSIGNMENT,
            "max_tier": MAX_TIER_SERVED,
            "max_length": MAX_MESSAGE_LENGTH,
            "configured": claude.is_configured(),
            "error": error,
            "draft": draft,
        },
        status=status,
    )


@require_http_methods(["GET"])
def conversation(request: HttpRequest, course_id: int, session_id: int) -> HttpResponse:
    """Read one of your own conversations."""
    if not request.user:
        return redirect("login")

    enrolled_course(request, course_id)
    # get_own_session is what makes it yours: someone else's id raises PermissionDenied, not a page.
    session = services.get_own_session(request.user, session_id)
    if session.course_id != course_id:
        raise PermissionDenied

    return render_conversation(request, session)


@csrf_protect
@require_http_methods(["GET", "POST"])
def send_tutor_message(request: HttpRequest, course_id: int, session_id: int) -> HttpResponse:
    """Ask the tutor. The tier is decided in services.send_message, never here and never by the form.

    A GET - a refresh, a bookmark, a copied link - goes back to the conversation rather than to a
    405, the same courtesy the library's upload URL gives.
    """
    if not request.user:
        return redirect("login")
    if request.method == "GET":
        return redirect("tutor-conversation", course_id=course_id, session_id=session_id)

    enrolled_course(request, course_id)
    if refusal := needs_confirmed_email(request):
        return refusal

    session = services.get_own_session(request.user, session_id)
    if session.course_id != course_id:
        raise PermissionDenied

    form = TutorMessageForm(request.POST)
    if not form.is_valid():
        return render_conversation(
            request,
            session,
            error=f"A question cannot be empty, and must be under {MAX_MESSAGE_LENGTH} characters.",
            draft=request.POST.get("text", ""),
            status=400,
        )

    try:
        services.send_message(request.user, session.pk, form.cleaned_data["text"], provider.reply_for)
    except claude.Declined:
        return render_conversation(
            request,
            session,
            error="The tutor would not answer that one. Try asking it differently.",
            draft=form.cleaned_data["text"],
        )
    except Exception as exc:  # noqa: BLE001 - a page must not 500 because the provider had a moment
        # Nothing was stored: the whole exchange is one transaction, so the tier has not moved and
        # the question can simply be asked again (F2).
        log.exception("The tutor failed to reply in session %s", session.pk)
        return render_conversation(
            request,
            session,
            error=f"The tutor could not be reached ({type(exc).__name__}). "
            "Your question was not sent - try again.",
            draft=form.cleaned_data["text"],
        )

    url = reverse("tutor-conversation", args=[course_id, session.pk])
    return redirect(f"{url}#end")


# --------------------------------------------------------------------------- the class room


def room_for_request(request: HttpRequest, course_id: int) -> CourseRoom:
    """This term's room for a course the caller is enrolled in, or 404.

    Shared by the page, its form and the JSON it polls, so all three agree on who may read a room.
    """
    course = enrolled_course(request, course_id)
    return rooms.room_for(course, current_term())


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
    message that calls the tutor in does, and that is where the check lives.
    """
    if not request.user:
        return redirect("login")
    return render_room(request, room_for_request(request, course_id))


@csrf_protect
@require_http_methods(["GET", "POST"])
def send_room_message(request: HttpRequest, course_id: int) -> HttpResponse:
    """Post one message to the room, and get the tutor's reply if it was addressed."""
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

    # Talking to classmates is free; calling the tutor in spends quota, so only that needs the
    # confirmed address.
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
