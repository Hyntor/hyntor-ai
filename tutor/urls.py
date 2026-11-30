"""Routes into the AI tutor.

The two hand-off views render no chat: the 1:1 tutor is a separate Streamlit service, so they check
who is asking and redirect with a signed token. /tutor/ opens it with no course attached;
/courses/<id>/tutor/ opens it for one course the student is enrolled in.

The class room (ADR-0014) is different - Django renders it, because a room is shared and has to be
stored where the enrollment and the materials already are. /courses/<id>/room/ is the page,
messages/ is where its form posts, and since/ is the JSON the page polls for what it has not drawn.
"""

from django.urls import path

from tutor import api, views

urlpatterns = [
    path("tutor/", views.tutor_chat, name="tutor-chat"),
    path("courses/<int:course_id>/tutor/", views.course_tutor, name="course-tutor"),
    path("courses/<int:course_id>/room/", views.course_room, name="course-room"),
    path("courses/<int:course_id>/room/messages/", views.send_room_message, name="room-send"),
    path("api/courses/<int:course_id>/room/since/", api.room_since, name="room-since"),
    path("api/tutor/sessions/", api.sessions, name="tutor-sessions"),
    path("api/tutor/sessions/<int:session_id>/", api.session_detail, name="tutor-session"),
    path("api/tutor/sessions/<int:session_id>/messages/", api.send, name="tutor-send"),
]
