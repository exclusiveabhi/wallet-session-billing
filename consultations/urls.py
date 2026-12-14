from rest_framework.routers import SimpleRouter

from .views import ConsultationSessionViewSet

router = SimpleRouter()
router.register("sessions", ConsultationSessionViewSet, basename="session")

urlpatterns = router.urls
