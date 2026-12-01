"""Sign up, sign in and sign out. ACC-2 (#15) adds route guards and renewal; ACC-4 (#17) adds throttling."""

import logging

from django.conf import settings
from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db import IntegrityError, transaction
from django.http import HttpRequest, HttpResponse
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils import timezone
from django.utils.crypto import constant_time_compare
from django.views.decorators.http import require_http_methods

from accounts import google_oauth
from accounts.models import University, User
from accounts.passwords import (
    MIN_PASSWORD_LENGTH,
    UNUSABLE_PASSWORD_HASH,
    dummy_verify,
    hash_password,
    validate_password,
    verify_password,
)
from accounts.sessions import clear_session_cookie, end_session, set_session_cookie, start_session

log = logging.getLogger(__name__)

# One message for an unknown email and for a wrong password alike, so neither reveals which (T1).
SIGN_IN_FAILED = "Email or password is incorrect."

UNKNOWN_DOMAIN = (
    "Hyntor accounts are tied to a registered university. We do not recognise that email domain yet - "
    "ask an administrator to register it."
)
# A duplicate signup does reveal that the address is taken (T1). That is a deliberate trade: the
# alternative is to accept the form and send nothing, which strands a real person who simply forgot
# they had signed up. The address is already discoverable inside a university anyway.
EMAIL_TAKEN = "An account already exists for that email address. Sign in instead."


@require_http_methods(["GET", "POST"])
def login_view(request: HttpRequest) -> HttpResponse:
    """Sign in with an email address and password (ACC-2).

    GET renders the form; POST checks the password and starts a session. Every failure returns the
    same message and status, so the page cannot be used to discover which addresses have accounts.
    """
    if request.user:
        return redirect("home")

    if request.method == "GET":
        return render(request, "accounts/login.html", {"google_enabled": google_oauth.is_configured()})

    email = User.normalize_email(request.POST.get("email", ""))
    password = request.POST.get("password", "")
    failed = {"error": SIGN_IN_FAILED, "email": email, "google_enabled": google_oauth.is_configured()}

    user = User.objects.filter(email=email).first()
    if user is None:
        # Hash anyway, so the response time does not reveal which addresses exist (T1).
        dummy_verify(password)
        return render(request, "accounts/login.html", failed, status=401)

    # An account created through Google has no usable password, so this always fails - and it fails
    # with the same message as a wrong password, revealing nothing about how the account signs in.
    if not verify_password(user.password_hash, password):
        return render(request, "accounts/login.html", failed, status=401)
    # successfully signed in
    _session, token = start_session(user)
    response = redirect("home")
    set_session_cookie(response, token)
    return response


@require_http_methods(["POST"])
def logout_view(request: HttpRequest) -> HttpResponse:
    """Sign out (A6).

    Deletes the session row as well as clearing the cookie, so a copy of the cookie taken earlier
    stops working too. POST only, so a stray image tag cannot sign someone out.
    """
    token = request.COOKIES.get(settings.SESSION_COOKIE_NAME)
    if token:
        end_session(token)
    response = redirect("login")
    clear_session_cookie(response)
    return response


@require_http_methods(["GET", "POST"])
def signup_view(request: HttpRequest) -> HttpResponse:
    """Create an account, if the email belongs to a registered university (ACC-3, #16).

    A refused signup creates nothing. Every failure path returns before any row is written, and the
    one write that can race another request is wrapped in a transaction.
    """
    if request.user:
        return redirect("home")

    context = {"min_password_length": MIN_PASSWORD_LENGTH, "google_enabled": google_oauth.is_configured()}
    if request.method == "GET":
        return render(request, "accounts/signup.html", context)

    email = User.normalize_email(request.POST.get("email", ""))
    display_name = request.POST.get("display_name", "").strip()
    password = request.POST.get("password", "")
    # Keep what they typed so a refused form does not make them start again. The password is never
    # sent back to the browser.
    context |= {"email": email, "display_name": display_name}

    # Every rejected signup returns the same page with an error message, so no one can discover
    # which addresses are registered.
    def refuse(message: str) -> HttpResponse:
        return render(request, "accounts/signup.html", context | {"error": message}, status=400)

    if not display_name:
        return refuse("Enter the name you want other students to see.")

    # Exactly one @, and something on each side of it. "a@b@example.edu" is refused here.
    local, separator, domain = email.partition("@")
    if not separator or not local or "@" in domain:
        return refuse("Enter a valid email address.")

    password_problem = validate_password(password)
    if password_problem:
        return refuse(password_problem)

    university = University.objects.filter(email_domain=University.normalize_domain(domain)).first()
    if university is None:
        # Refused before anything is created, which is the point of A2: no orphan rows.
        return refuse(UNKNOWN_DOMAIN)

    if User.objects.filter(email=email).exists():
        return refuse(EMAIL_TAKEN)

    try:
        with transaction.atomic():
            # Fields are named one by one rather than passed through from the form, so a posted
            # "platform_role": "admin" is ignored instead of making an administrator (T2).
            user = User.objects.create(
                university=university,
                email=email,
                display_name=display_name,
                password_hash=hash_password(password),
            )
    except IntegrityError:
        # Another request created the same address between the check above and this write.
        return refuse(EMAIL_TAKEN)

    _session, token = start_session(user)
    response = redirect("home")
    set_session_cookie(response, token)
    return response


# --------------------------------------------------------------------------- sign in with Google

# Holds `state` and `nonce` between leaving for Google and coming back. A signed cookie rather than
# a database row: it is needed for seconds, by one browser, and nothing else ever reads it.
GOOGLE_FLOW_COOKIE = "hyntor_google_flow"
GOOGLE_FLOW_SALT = "accounts.google.flow"
GOOGLE_FLOW_MAX_AGE_SECONDS = 600

GOOGLE_SIGN_IN_FAILED = "Could not finish signing in with Google. Please try again."


def _google_redirect_uri(request: HttpRequest) -> str:
    """The callback address, built from the request so one setting serves local and deployed runs.

    It has to match an Authorised redirect URI in Google Cloud Console character for character.
    """
    return request.build_absolute_uri(reverse("google-callback"))


@require_http_methods(["GET"])
def google_start_view(request: HttpRequest) -> HttpResponse:
    """Send the browser to Google, remembering what we need to check when it comes back."""
    if request.user:
        return redirect("home")
    if not google_oauth.is_configured():
        return render(request, "accounts/google_not_configured.html", status=503)

    state, nonce = google_oauth.new_state_and_nonce()
    response = redirect(google_oauth.build_authorization_url(_google_redirect_uri(request), state, nonce))
    response.set_cookie(
        GOOGLE_FLOW_COOKIE,
        signing.dumps({"state": state, "nonce": nonce}, salt=GOOGLE_FLOW_SALT),
        max_age=GOOGLE_FLOW_MAX_AGE_SECONDS,
        httponly=True,
        samesite="Lax",  # Must survive Google's redirect back, so not Strict.
        secure=not settings.DEBUG,
    )
    return response


@require_http_methods(["GET"])
def google_callback_view(request: HttpRequest) -> HttpResponse:
    """Where Google sends the browser back. Creates or signs in the account."""
    if request.user:
        return redirect("home")

    def refuse(message: str, status: int = 400) -> HttpResponse:
        context = {"error": message, "google_enabled": google_oauth.is_configured()}
        response = render(request, "accounts/login.html", context, status=status)
        response.delete_cookie(GOOGLE_FLOW_COOKIE)
        return response

    # The user pressed Cancel, or Google declined. Not an error worth alarming them about.
    if request.GET.get("error"):
        return refuse("Google sign-in was cancelled.", status=400)

    try:
        flow = signing.loads(
            request.COOKIES.get(GOOGLE_FLOW_COOKIE, ""),
            salt=GOOGLE_FLOW_SALT,
            max_age=GOOGLE_FLOW_MAX_AGE_SECONDS,
        )
    except signing.BadSignature:
        # Missing, tampered with, or older than ten minutes.
        return refuse("That Google sign-in link has expired. Please start again.")

    # The CSRF check for this callback: a response started in another browser cannot finish here.
    if not request.GET.get("state") or not constant_time_compare(request.GET["state"], flow["state"]):
        return refuse(GOOGLE_SIGN_IN_FAILED)

    code = request.GET.get("code")
    if not code:
        return refuse(GOOGLE_SIGN_IN_FAILED)

    try:
        identity = google_oauth.exchange_code_for_identity(code, _google_redirect_uri(request), flow["nonce"])
    except google_oauth.GoogleAuthError as exc:
        return refuse(str(exc))

    # Google confirms the address is theirs. Without that claim we know nothing more than a typed
    # email would tell us, so the whole point of this route is gone.
    if not identity.email_verified:
        return refuse("That Google account's email address is not confirmed.")

    domain = identity.email.rpartition("@")[2]
    university = University.objects.filter(email_domain=University.normalize_domain(domain)).first()
    if university is None:
        # Same rule as a password signup: Google proves who you are, not that you may join (A1).
        return refuse(UNKNOWN_DOMAIN, status=403)

    user = User.objects.filter(email=identity.email).first()
    if user is None:
        with transaction.atomic():
            user = User.objects.create(
                university=university,
                email=identity.email,
                display_name=identity.display_name or identity.email.partition("@")[0],
                # No password: this account signs in through Google only.
                password_hash=UNUSABLE_PASSWORD_HASH,
                email_verified_at=timezone.now(),
            )
    elif not user.email_verified_at:
        # An existing password account proves itself by signing in with Google once. This is how
        # verification happens for everyone: there is no separate confirmation email.
        user.email_verified_at = timezone.now()
        user.save(update_fields=["email_verified_at"])

    _session, token = start_session(user)
    response = redirect("home")
    set_session_cookie(response, token)
    response.delete_cookie(GOOGLE_FLOW_COOKIE)
    return response


@require_http_methods(["GET"])
def profile_view(request: HttpRequest) -> HttpResponse:
    """The signed-in person's own details and the courses they are in.

    Read-only for now: it answers "who am I signed in as, and what am I enrolled in". Editing a
    name or leaving a course happens elsewhere.
    """
    if not request.user:
        return redirect("login")

    # Imported here rather than at module scope: accounts is the lower-level app, and importing
    # courses at the top would make the two import each other.
    from courses.terms import current_term, term_label
    from courses.views import joined_courses

    return render(
        request,
        "accounts/profile.html",
        {
            "my_courses": joined_courses(request.user),
            "term": term_label(current_term()),
        },
    )


# --------------------------------------------------------------------------- confirming by hand


@require_http_methods(["GET", "POST"])
def verify_emails_view(request: HttpRequest) -> HttpResponse:
    """Administrators confirm email addresses by hand (ACC-5, #35).

    Signing in with Google is the only automatic way an address gets confirmed, so a student who
    signed up with a password and has no Google account at their university has no route to the AI
    tutor. This page is that route: an administrator who is satisfied the person is real confirms
    the address, and the tutor opens for them.

    GET lists every account still waiting, oldest first, since they have waited longest. POST
    confirms one and comes back here, so a refresh does not post again.
    """
    if not request.user:
        return redirect("login")
    # Confirming an address is what opens the AI tutor, which spends the team's quota (T6, N9), so
    # only an administrator may do it. A learner is refused even when confirming themselves.
    if not request.user.is_admin:
        raise PermissionDenied

    if request.method == "POST":
        user_id = request.POST.get("user_id", "")
        # A non-numeric id reaching the database layer raises ValueError, a 500 rather than a no-op.
        if not user_id.isdigit():
            return redirect("verify-emails")

        # Only an unconfirmed account is touched, so a second click - or a second administrator
        # acting at the same moment - keeps the first timestamp instead of overwriting it.
        confirmed = User.objects.filter(pk=user_id, email_verified_at__isnull=True).update(
            email_verified_at=timezone.now()
        )
        if confirmed:
            # Ids, not addresses: enough to trace who confirmed whom without copying email into logs.
            log.info("Administrator %s confirmed the email address of user %s", request.user.pk, user_id)
        return redirect(f"{reverse('verify-emails')}?verified={user_id}")

    # ?verified=<id> is where a confirmation lands. Looked up rather than trusted, so the message
    # only ever names an account that really is confirmed now.
    verified = request.GET.get("verified", "")
    just_confirmed = None
    if verified.isdigit():
        just_confirmed = User.objects.filter(pk=verified, email_verified_at__isnull=False).first()

    waiting = (
        User.objects.filter(email_verified_at__isnull=True)
        .select_related("university")
        .order_by("created_at", "pk")
    )
    context = {"waiting": waiting, "just_confirmed": just_confirmed}
    return render(request, "accounts/verify_emails.html", context)
