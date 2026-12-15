
# =========================================================
# DATUS REPORTCONNECT
# IB PYP REPORT DELIVERY MANAGEMENT SYSTEM
#
# FILE: config/urls.py
# DESCRIPTION: Main project URL configuration
# =========================================================


# =========================================================
# 01. REQUIRED IMPORTS
# =========================================================
from django.contrib import admin
from django.urls import path, include
from django.contrib.auth import views as auth_views
from django.conf import settings
from django.conf.urls.static import static
from django.contrib.staticfiles import finders
from django.http import FileResponse, Http404, JsonResponse
from django.views.decorators.http import require_safe


# =========================================================
# 02. PWA SERVICE WORKER VIEW
# =========================================================
@require_safe
def service_worker(request):
    file_path = finders.find(
        "pwa/service-worker.js"
    )
    if not file_path:
        raise Http404(
            "Datus ReportConnect service worker not found."
        )

    response = FileResponse(
        open(file_path, "rb"),
        content_type="application/javascript"

    )

    response["Service-Worker-Allowed"] = "/"
    response["Cache-Control"] = "no-cache"
    return response


# =========================================================
# 03. PWA APPLICATION HEALTH CHECK
# =========================================================
@require_safe
def pwa_health_check(request):
    response = JsonResponse({
        "status": "online",
        "application": "Datus ReportConnect"
    })

    response["Cache-Control"] = (
        "no-store, no-cache, must-revalidate, max-age=0"
    )

    return response



# 04. MAIN URL CONFIGURATION
urlpatterns = [
    path("admin/",admin.site.urls),
    path("service-worker.js",service_worker,name="service_worker"),
    path("pwa/health/",pwa_health_check,name="pwa_health_check"),
    path("accounts/login/",auth_views.LoginView.as_view(template_name="registration/login.html",redirect_authenticated_user=True),name="login"),  
    path("accounts/logout/",auth_views.LogoutView.as_view(),name="logout"),
    path("accounts/password-change/",auth_views.PasswordChangeView.as_view( template_name=( "registration/password_change_form.html" ), success_url="/profile/"),name="password_change"),
    path("",include("core.urls")),
    ]



# 05. DEVELOPMENT MEDIA FILE CONFIGURATION
if settings.DEBUG:

    urlpatterns += static(
        settings.MEDIA_URL,
        document_root=settings.MEDIA_ROOT
    )

# END OF PROJECT URL CONFIGURATION
