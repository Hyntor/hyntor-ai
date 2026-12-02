"""Routes into the AI tutor, all rendered by this app (ADR-0015).

A student has two places to talk. Their own conversations live under /courses/<id>/tutor/: the page
lists them, start/ opens one in concept or assignment mode, and each conversation has its own
address so it can be linked and come back to. The class room, shared with the whole class, is
/courses/<id>/room/, with since/ as the JSON its page polls for messages it has not drawn.

The JSON API under /api/tutor/ is the same operations for a caller that is not a browser. Both it
and the pages go through tutor/services.py, so the hint tier is decided in one place whichever
door is used.
"""

from django.urls import path

from tutor import api, views

urlpatterns = [
    path("courses/<int:course_id>/tutor/", views.course_tutor, name="course-tutor"),
    path("courses/<int:course_id>/tutor/start/", views.start_conversation, name="tutor-start"),
    path(
        "courses/<int:course_id>/tutor/<int:session_id>/",
        views.conversation,
        name="tutor-conversation",
    ),
    path(
        "courses/<int:course_id>/tutor/<int:session_id>/messages/",
        views.send_tutor_message,
        name="tutor-message-send",
    ),
    path("courses/<int:course_id>/room/", views.course_room, name="course-room"),
    path("courses/<int:course_id>/room/messages/", views.send_room_message, name="room-send"),
    path("api/courses/<int:course_id>/room/since/", api.room_since, name="room-since"),
    path("api/tutor/sessions/", api.sessions, name="tutor-sessions"),
    path("api/tutor/sessions/<int:session_id>/", api.session_detail, name="tutor-session"),
    path("api/tutor/sessions/<int:session_id>/messages/", api.send, name="tutor-send"),
]
