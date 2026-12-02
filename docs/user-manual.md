# Hyntor User Manual

**Version 1.0 · CSCI 3087 Final Project · Milestone 4**

---

## Purpose of this document

Hyntor is a course library and AI tutor for university students. It keeps everything a course has
ever shared in one place, across every term, and answers questions from those materials with a hint
before a solution.

This manual has two audiences.

**If you are a student**, sections 1 to 3 tell you how to create an account, join the courses you
are taking this term, find and share course materials, talk to your class and to the AI tutor in a
shared class room, and get tiered help with an assignment from your own private tutor. You do not
need to install anything: Hyntor is a website, and it works on a phone browser as well as a laptop.

**If you are an administrator**, sections 4 and 5 tell you how to install Hyntor, set up its
database, register a university, confirm a student's email address, index shared files, and deploy
the site.

| If you are | Read |
| --- | --- |
| A student | Sections 1–3, and 6 if something goes wrong |
| An administrator setting Hyntor up | Sections 4–5, and 1–3 to understand what students see |

---

## Table of contents

1. [Before you start](#1-before-you-start)
2. [Getting into Hyntor](#2-getting-into-hyntor)
   - 2.1 [Creating an account](#21-creating-an-account)
   - 2.2 [Signing in](#22-signing-in)
   - 2.3 [Getting your email confirmed](#23-getting-your-email-confirmed)
   - 2.4 [Signing out](#24-signing-out)
3. [Using Hyntor as a student](#3-using-hyntor-as-a-student)
   - 3.1 [Your courses page](#31-your-courses-page)
   - 3.2 [Joining a course](#32-joining-a-course)
   - 3.3 [Leaving a course](#33-leaving-a-course)
   - 3.4 [The course library](#34-the-course-library)
   - 3.5 [Sharing a file with your course](#35-sharing-a-file-with-your-course)
   - 3.6 [The class room](#36-the-class-room)
   - 3.7 [Your private tutor](#37-your-private-tutor)
   - 3.8 [Your profile](#38-your-profile)
4. [Installing Hyntor (administrators)](#4-installing-hyntor-administrators)
   - 4.1 [What you need](#41-what-you-need)
   - 4.2 [Installation](#42-installation)
   - 4.3 [Settings](#43-settings)
   - 4.4 [The database](#44-the-database)
   - 4.5 [Running the two services](#45-running-the-two-services)
5. [Administrator tasks](#5-administrator-tasks)
   - 5.1 [Registering a university](#51-registering-a-university)
   - 5.2 [Confirming a student's email address](#52-confirming-a-students-email-address)
   - 5.3 [Adding courses](#53-adding-courses)
   - 5.4 [Indexing uploaded files](#54-indexing-uploaded-files)
   - 5.5 [Deploying to Render](#55-deploying-to-render)
6. [Troubleshooting](#6-troubleshooting)
7. [Appendix: demo accounts](#7-appendix-demo-accounts)

---

## 1. Before you start

To use Hyntor you need:

- **A web browser.** Hyntor is a website; there is nothing to install.
- **A university email address at a registered university.** Hyntor refuses an address whose
  domain it does not recognise. If yours is refused, ask an administrator to register it
  (section 5.1).
- **Your university's Hyntor address.** Your administrator or instructor will give you this. In
  these instructions it is written as `http://localhost:8000`.

Hyntor works on a phone browser as well as a laptop.

---

## 2. Getting into Hyntor

When you open Hyntor without being signed in, you see the welcome page. It explains what Hyntor
does and offers two ways in: **Create account** and **Sign in**.

![The Hyntor welcome page, showing the heading "Your course materials, and a tutor that makes you think", buttons to create an account or sign in, and cards describing what Hyntor does.](img/user-manual/01-landing-top.png)

**Figure 1 — The welcome page.** The two buttons in the middle, and the two in the top right corner,
all lead to the same two places: creating an account, and signing in.

Scrolling down explains the three steps from signing up to a useful answer.

![The lower half of the welcome page, showing the "Your university only" card and a "How it works" section with three numbered steps: sign up and join a course, share what you have, and ask the tutor.](img/user-manual/02-landing-how-it-works.png)

**Figure 2 — "How it works" on the welcome page.** Sign up and join a course, share what you have,
then ask the tutor.

### 2.1 Creating an account

1. Click **Create account** in the top right corner, or **Create an account** in the middle of the
   welcome page.
2. Fill in the form:

![The "Create your account" page, with fields for your name, university email and password, a "Create account" button, and a "Continue with Google" button below it.](img/user-manual/04-create-account.png)

**Figure 3 — The account creation page.**

| Field | What to enter |
| --- | --- |
| **Your name** | The name other students in your courses will see. |
| **University email** | Your university address. The part after the `@` must belong to a registered university. |
| **Password** | At least 10 characters. |

3. Click **Create account**. You are signed in straight away and taken to your courses page.

**Or use Google instead.** Click **Continue with Google** and choose your university Google account.
This creates your account *and* confirms your email address in one step, which is the quickest way
to get the AI tutor working (see section 2.3). The Google button only appears if your administrator
has set Google sign-in up.

**If the form is refused**, the page comes back with a message explaining why and keeps what you
typed, so you do not have to start again. Common reasons:

- *"We do not recognise that email domain yet"* — your university is not registered. See section 5.1.
- *"An account already exists for that email address"* — sign in instead.
- The password is shorter than 10 characters.

### 2.2 Signing in

1. Click **Sign in**.
2. Enter your email address and password, then click **Sign in**.

![The Hyntor sign-in page, with email and password fields, a "Sign in" button, and a "Continue with Google" button.](img/user-manual/03-sign-in.png)

**Figure 4 — The sign-in page.**

If your details are wrong you see *"Email or password is incorrect."* Hyntor shows the same message
whether the address is unknown or the password is wrong, so nobody can use the page to find out
which email addresses have accounts.

**If you created your account with Google**, you have no password — use **Continue with Google**.

### 2.3 Getting your email confirmed

> **Read this if the tutor is not working for you.**

Hyntor only lets you use the **AI tutor** once it knows you can receive mail at your address. Every
tutor reply costs the university money, so an account that has proved nothing does not get one.

Everything else — joining courses, browsing the library, uploading files, and chatting with your
classmates in a class room — works straight away without this.

There are two ways to get confirmed:

1. **Sign in with Google** at the same email address. This confirms it immediately and is by far the
   easier route.
2. **Ask an administrator** to confirm it by hand (section 5.2).

You can check your own status at any time on your profile page (section 3.8), under
**Email confirmed**.

> **Note for your administrator:** creating an account with a password alone does *not* confirm the
> address, and Hyntor has no "send me a confirmation email" button yet. On a deployment where Google
> sign-in has not been set up, every account has to be confirmed by hand before anyone can use the
> tutor. Email verification is planned and will remove this step.

### 2.4 Signing out

Click **Sign out** in the top right corner of any page. This ends your session on the server as well
as in your browser, so a copy of your session taken earlier stops working too.

---

## 3. Using Hyntor as a student

### 3.1 Your courses page

After signing in you land on your courses page. It shows one card per course you have joined for
the current term. Each card links to that course's **class room**, its **library**, and the
**private tutor**.

![The signed-in courses page, headed "Welcome back, Addison Brawley", with the university and term beneath it, two course cards for CSCI 3043 and CSCI 3087 each offering Open the tutor, Class room, Library and Leave, and a "Join a course" dropdown below.](img/user-manual/05-your-courses.png)

**Figure 5 — Your courses page.** One card per course you have joined this term. The "Join a course" picker underneath is section 3.2.

### 3.2 Joining a course

1. On your courses page, scroll to the course picker below your cards.
2. Open the dropdown. Courses are grouped by level — *1000 level*, *2000 level*, and so on — because
   the catalogue is long.
3. Tick every course you are taking this term. You can pick your whole timetable at once rather
   than submitting the page several times.
4. Click the join button.

You are enrolled for the **current term only**. Joining does not give you last year's class rooms,
but it does give you every document the course has ever shared (section 3.4).

![The course picker dropdown open, listing courses under headings for 1000 level, 2000 level and 3000 level, with CSCI 1004 highlighted.](img/user-manual/06-course-picker.png)

**Figure 6 — The course picker.** Courses are grouped by level so the catalogue is easy to scan.

### 3.3 Leaving a course

Click **Leave** on the course card. This removes you from the course **for this term only** —
earlier terms you took are left alone, and anything you shared stays in the library for the people
still taking it.

### 3.4 The course library

The library is the course's own page. It lists **every material anyone has ever shared in that
course, from every term** — notes shared last spring are still there for someone who joins in the
autumn.

On the library page you can:

- **Filter by title** — type into the search box and click **Filter**. Click **Clear** to see
  everything again.
- **See who shared what** — each material shows its type, who uploaded it, and when.
- **See the class roster** for this term, and a count of past-term contributors — the students whose
  notes you are reading.
- **See whether the tutor can read a file** — each material carries a badge:

| Badge | Meaning |
| --- | --- |
| **Indexed** | Hyntor has read the text. The tutor can use this document when it answers. |
| **Pending** | Hyntor has not read it yet. |
| **Failed** | Hyntor could not read the text. The file is still here, but the tutor cannot use it. |

![The CSCI 3087 library page: buttons for Open the tutor and Class room, a "Filter by title" box, a notice that nothing has been shared in this course yet, a "Share a file" form with a file picker and an optional title, and a "Who is here" roster.](img/user-manual/07-course-library.png)

**Figure 7 — A course library, before anything has been shared.** Once materials are uploaded they are listed above the "Share a file" form, each with the badge described below. The same page carries the upload form (section 3.5) and the roster.

### 3.5 Sharing a file with your course

1. Open the course library.
2. In the upload form, choose a file and optionally type a title. If you leave the title blank,
   Hyntor uses the file's name.
3. Click the upload button.

**What you can upload:** PDF (`.pdf`), Word (`.docx`) and PowerPoint (`.pptx`) files, up to **25 MB**.

Hyntor checks the *contents* of the file, not its name, so renaming a photo to `notes.pdf` will not
get it in.

**What happens next.** Hyntor reads the text out of your file immediately, splits it into passages,
and marks the material **Indexed**. From that moment the tutor can answer from it — including for
students in later terms.

**If the upload is refused**, the message appears above the list and explains why:

| Message | What to do |
| --- | --- |
| *"That file is larger than the 25 MB limit."* | Split or compress the file. |
| *"Only PDF, Word (.docx) and PowerPoint (.pptx) files can be uploaded."* | Convert it to one of those. |
| *"This file is already in the library…"* | Someone has already shared it. The message links to it. |
| *"That file looks damaged and could not be read."* | The file is corrupt — try re-saving it. |

**If your file shows as "Failed"** after uploading, the upload worked but Hyntor could not read any
text. The usual cause is a **scanned PDF**: scanned pages are pictures, so there are no words to
read. A PDF whose text you can select and copy will work.

The **Share a file** form is the lower half of Figure 7.

### 3.6 The class room

Every course has a **class room**: one shared chat for everyone taking that course **this term**,
with the AI tutor in it.

**To open it:** click **Class room** on the course card, or on the course library page.

**Talking to your class.** Type in the box at the bottom and click **Send**. Everyone else in the
room sees your message within a few seconds without refreshing.

**Bringing in the tutor.** Write `@tutor` anywhere in your message:

```
@tutor what happens when two keys collide in a hash table?
```

The tutor answers that message and stays out of everything else, so you and your classmates can talk
normally without it interrupting.

**The tutor can read every document your course has ever shared**, from every term — not just this
one. When it uses one, it names the document and shows a **Drawing on:** line underneath its reply,
so you can open the library and read the original for yourself.

**What the class room will not do.** The room is for understanding ideas. If you ask it for the
answer to an assignment, it will refuse and help you reason toward it instead. For graded work, use
your private tutor (section 3.7), where help arrives in stages.

> **Separate rooms each term.** The autumn class and the spring class have different rooms, so you
> are not dropped into three years of other people's conversations. Documents are shared across all
> terms; conversations are not.

![The CSCI 3087 class room, showing a student message "hello classmates!", a second message reading "@tutor give me the answer", and a tinted reply from the Hyntor tutor explaining that it will not give the answer to graded work but will help work through it.](img/user-manual/08-class-room.png)

**Figure 8 — A class room.** Student messages are plain; the tutor's reply is tinted so you can tell at a glance who is a classmate and who is not. Here the tutor was asked for an assignment answer and declined, which is the behaviour described above.

Figure 8 shows exactly this: the tutor was asked to "give me the answer" and offered hints instead.

### 3.7 Your private tutor

Your private tutor is a one-to-one conversation nobody else can see. Open it with **Open the tutor**
on the course library page, or from a course on your profile.

**Two modes:**

| Mode | Use it for | How it answers |
| --- | --- | --- |
| **Concept** | Understanding an idea | Explains freely. |
| **Assignment** | Graded work | Helps in stages — see below. |

**How assignment mode helps.** Help arrives in tiers, and the tier rises each time you come back:

1. **Tier 1 — Goal restated.** It puts the question in its own words so you can check you have
   understood it. It will not name the method.
2. **Tier 2 — Concept named.** It names the technique the question is about and why it applies.
3. **Tier 3 — First step.** It outlines the first step and stops.

It never gives the full worked solution in assignment mode. This is deliberate: Hyntor is built to
help you learn, not to hand in your homework.

**Attaching a file.** You can attach one PDF or TXT file to a tutor session and ask questions about
it. Use the file picker above the chat box, shown in Figure 9.

**If you see "The AI is not connected on this site yet"**, your email address has not been confirmed
— see section 2.3 — or your administrator has not finished setting Hyntor up.

![The private Hyntor tutor page: a heading, "Signed in as Addison Brawley", an optional PDF or TXT upload box, the tutor's opening greeting, and a box reading "Ask about your course...". A sidebar shows how many questions have been asked, a "Start over" button and a link back to Hyntor.](img/user-manual/09-private-tutor.png)

**Figure 9 — Your private tutor, before you have asked anything.** The sidebar counts your questions and lets you start the conversation again.

> **The upload box says "200MB per file", but that is the file picker's own default label.** A file larger than **25 MB** is refused, the same limit the library uses.

### 3.8 Your profile

Click the circle with your initials in the top right corner. Your profile shows your name, email
address, university, **whether your email is confirmed**, and the courses you have joined this term.

---

## 4. Installing Hyntor (administrators)

### 4.1 What you need

| Requirement | Notes |
| --- | --- |
| **Python 3.12 or newer** | Check with `python --version`. The project is tested on 3.12 and 3.14. |
| **Git** | To clone the repository. |
| **A database** | Nothing to install for development: Hyntor uses a SQLite file. PostgreSQL is used in production. |
| **An Anthropic API key** | Only needed for the AI tutor. Without one, everything else works and the tutor says it is not configured. |
| **Google OAuth credentials** | Optional. Without them the Google button is hidden — but see the note in section 2.3. |

### 4.2 Installation

```sh
# 1. Get the code
git clone https://github.com/Hyntor/hyntor-ai.git
cd hyntor-ai

# 2. Create and activate a virtual environment
python -m venv .venv
.venv\Scripts\Activate.ps1        # Windows PowerShell
# source .venv/Scripts/activate   # Windows Git Bash
# source .venv/bin/activate       # macOS and Linux

# 3. Install dependencies
pip install -r requirements-dev.txt

# 4. Create your settings file
cp .env.example .env

# 5. Create the database tables
python manage.py migrate

# 6. Load the demo data
python manage.py seed

# 7. Start the site
python manage.py runserver
```

Hyntor is now at **http://localhost:8000**.

`requirements-dev.txt` installs everything, including the tutor service and the linter.
`requirements.txt` alone is enough to run the website.

### 4.3 Settings

Settings live in a file called `.env` at the top of the project. `.env.example` is a copy with every
setting listed and explained; the defaults work for local development.

**`.env` is never committed to the repository.** It holds real keys.

| Setting | What it does |
| --- | --- |
| `DJANGO_SECRET_KEY` | Signs cookies. Leave empty in development; **must** be set in production. |
| `DJANGO_DEBUG` | `1` in development, `0` in production. |
| `DJANGO_ALLOWED_HOSTS` | Comma-separated hostnames the site answers on. |
| `DATABASE_URL` | Leave empty for SQLite. Set to a `postgres://…` address in production. |
| `STORAGE_DIR` | Where uploaded files are kept. Defaults to `.storage`. |
| `ANTHROPIC_API_KEY` | The AI tutor's key. **Needed by both services.** Empty means no tutor. |
| `ANTHROPIC_MODEL` | Optional. Leave empty to use the default model. |
| `TUTOR_CHAT_URL` | Address of the tutor service, e.g. `http://localhost:8501`. |
| `HANDOFF_SECRET` | Shared secret that signs the sign-in hand-off to the tutor service. |
| `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET` | Sign in with Google. Both empty hides the button. |

### 4.4 The database

**You do not create tables by hand.** Hyntor's schema is defined in migration files in the
repository, and this command creates or updates every table:

```sh
python manage.py migrate
```

Run it after installing, and again after every update that adds a migration.

**Development** uses a SQLite file called `dev.sqlite3`, created automatically. There is no server
to install.

**Production** uses PostgreSQL. Set `DATABASE_URL` and run the same `migrate` command — nothing else
changes.

**What is stored:** universities, user accounts and sessions, courses and enrollments, uploaded
materials and the text extracted from them, private tutor conversations, and class room messages.
Uploaded files themselves are kept on disk under `STORAGE_DIR`, not in the database.

**To start over** and wipe all data, stored files and demo accounts:

```sh
python manage.py reset_demo
```

### 4.5 Running the two services

Hyntor is two programs:

| Service | What it is | Needed for |
| --- | --- | --- |
| **The website** | Django | Everything: accounts, courses, library, class rooms |
| **The tutor service** | Streamlit | The private one-to-one tutor only |

The class rooms are part of the website, so they work without the second service.

To run the private tutor locally, open a **second terminal** at the top of the project:

```sh
.venv\Scripts\Activate.ps1
streamlit run tutor_chat/tutor.py --server.port 8501
```

Then set `TUTOR_CHAT_URL="http://localhost:8501"` in `.env` and restart the website.

> **Run it from the top of the project**, not from inside `tutor_chat/`, or it will not find `.env`.

Opening `http://localhost:8501` directly is refused — the tutor service only accepts visitors who
arrive with a signed token from the website.

---

## 5. Administrator tasks

Hyntor has no admin web page. These tasks are done with commands, run from the top of the project
with the virtual environment active.

> **Two of these are temporary.** Registering a university (5.1) and confirming an email address
> (5.2) are manual today. Email verification and university self-registration are planned, and both
> will remove the need for an administrator to step in.

### 5.1 Registering a university

Nobody can create an account until their email domain is registered.

```sh
python manage.py shell
```

Then:

```python
from accounts.models import University

University.objects.create(name="University of Mississippi", email_domain="go.olemiss.edu")
```

Anyone with an `@go.olemiss.edu` address can now sign up.

### 5.2 Confirming a student's email address

This is what opens the AI tutor for a student who signed up with a password (section 2.3).

```sh
python manage.py shell
```

```python
from django.utils import timezone
from accounts.models import User

user = User.objects.get(email="student@go.olemiss.edu")
user.email_verified_at = timezone.now()
user.save(update_fields=["email_verified_at"])
```

To confirm everyone at one university at once:

```python
User.objects.filter(university__email_domain="go.olemiss.edu", email_verified_at=None).update(
    email_verified_at=timezone.now()
)
```

### 5.3 Adding courses

`python manage.py seed` loads the full CSCI catalogue for the University of Mississippi and is safe
to run repeatedly. To add one course by hand:

```python
from accounts.models import University
from courses.models import Course

university = University.objects.get(email_domain="go.olemiss.edu")
Course.objects.create(university=university, code="CSCI 4999", title="Special Topics")
```

### 5.4 Indexing uploaded files

Files uploaded through the website are read automatically. This command is for everything else —
demo files, or anything uploaded before this feature existed:

```sh
python manage.py extract_materials              # read every unread material
python manage.py extract_materials --failed     # try the failed ones again
python manage.py extract_materials --all        # read everything again
python manage.py extract_materials --course 3   # one course only
```

A material the tutor cannot read is marked **Failed** and the reason is written to the server log.
Running it again is always safe.

### 5.5 Deploying to Render

The whole deployment is described by `render.yaml` in the repository, so the services are not
configured by clicking around a dashboard.

1. In Render: **New > Blueprint**, connect the repository, branch `main`.
2. Render proposes three services: `hyntor-web`, `hyntor-tutor` and `hyntor-db`.
3. Render asks for the values that are not in the file, because secrets do not belong in a
   repository:
   - `SEED_PASSWORD` on `hyntor-web` — the password for the demo accounts on the live site. **Do
     not reuse the published demo password**; the site is public.
   - `ANTHROPIC_API_KEY` on **both** `hyntor-web` and `hyntor-tutor`. Both services call the AI.
   - `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` on `hyntor-web`, if you want Google sign-in.
4. Click **Apply**. The first deploy takes a few minutes.

Afterwards, merging into `main` deploys automatically — but only once the automated tests have
passed on that commit. A commit with failing tests is never deployed.

**Free-tier limits:** services sleep when idle and take about a minute to wake, so open both pages
before a demonstration. The free database expires after 30 days. Uploaded files do not survive a
deploy on the free tier.

---

## 6. Troubleshooting

| What you see | Why | What to do |
| --- | --- | --- |
| *"We do not recognise that email domain yet"* when signing up | Your university is not registered | Ask an administrator — section 5.1 |
| *"Email or password is incorrect"* but you are sure it is right | You created the account with Google, so it has no password | Use **Continue with Google** |
| The **Continue with Google** button is missing | Google sign-in is not set up on this deployment | Ask an administrator — section 4.3 |
| *"The AI is not connected on this site yet"* | Your email is not confirmed, or no API key is set | Section 2.3, or ask an administrator |
| *"Confirm your email address before calling the tutor in"* in a class room | Same as above. You can still talk to your class | Section 2.3 |
| A class room gives **Page not found** | You are not enrolled in that course **this term** | Join it for this term — section 3.2 |
| Your uploaded file shows **Failed** | Hyntor could not read any text, usually a scanned PDF | Upload a version whose text can be selected |
| The tutor ignores a document you uploaded | Its badge is **Pending** or **Failed**, so there is nothing to read | Check the badge; ask an administrator to run section 5.4 |
| The tutor says it could not be reached | The AI service is temporarily unavailable | Try again in a moment |
| Your message posted but the tutor did not reply | Your message did not contain `@tutor`, or the AI call failed | Check the spelling of `@tutor` |
| The class room does not update on its own | JavaScript is switched off in your browser | The page still works — sending a message reloads it |
| The tutor page says *"This link is not valid or has expired"* | Tutor links are short-lived | Go back to Hyntor and click **Open the tutor** again |

---

## 7. Appendix: demo accounts

`python manage.py seed` creates these accounts for demonstrations. All use the password
`hyntor-demo-password`.

| Email | Enrolled in |
| --- | --- |
| `learner1@example.edu` | CSCI 1010, **2026-SP** |
| `learner2@example.edu` | CSCI 1010, **2026-FA** |
| `maintainer@example.edu` | CSCI 1010, 2026-SP and 2026-FA |
| `admin@example.edu` | — |

> **Choosing a demo account.** Class rooms need enrollment in the **current** term. If the current
> term is 2026-FA, `learner1` is enrolled only in 2026-SP and will get a **Page not found** on the
> class room. Use `learner2` and `maintainer@example.edu` to demonstrate a conversation between two
> students.

The demo course has three materials — a PDF, a Word document and a PowerPoint — written by the team
for the demonstration. They are not copyrighted course files.

---

*End of manual.*
