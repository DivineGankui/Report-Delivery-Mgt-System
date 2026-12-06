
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
from django.http import FileResponse, Http404
from django.views.decorators.http import require_safe


# =========================================================
# 02. PWA SERVICE WORKER VIEW
# =========================================================

@require_safe
def service_worker(request):

    # Locate the service worker in the static directory.

    file_path = finders.find(
        "pwa/service-worker.js"
    )

    # Return a 404 response if the file does not exist.

    if not file_path:

        raise Http404(
            "Datus ReportConnect service worker not found."
        )

    # Serve the JavaScript file from the root URL.

    response = FileResponse(

        open(file_path, "rb"),

        content_type="application/javascript"

    )

    # Allow the service worker to control the entire app.

    response["Service-Worker-Allowed"] = "/"

    # Prevent outdated service worker versions being cached.

    response["Cache-Control"] = "no-cache"

    return response


# =========================================================
# 03. MAIN URL CONFIGURATION
# =========================================================

urlpatterns = [


    # -----------------------------------------------------
    # 03.1 DJANGO ADMINISTRATION
    # -----------------------------------------------------

    path(
        "admin/",
        admin.site.urls
    ),


    # -----------------------------------------------------
    # 03.2 PWA SERVICE WORKER
    # -----------------------------------------------------

    path(
        "service-worker.js",
        service_worker,
        name="service_worker"
    ),


    # -----------------------------------------------------
    # 03.3 USER LOGIN
    # -----------------------------------------------------

    path(
        "accounts/login/",
        auth_views.LoginView.as_view(
            template_name="registration/login.html",
            redirect_authenticated_user=True
        ),
        name="login"
    ),


    # -----------------------------------------------------
    # 03.4 USER LOGOUT
    # -----------------------------------------------------

    path(
        "accounts/logout/",
        auth_views.LogoutView.as_view(),
        name="logout"
    ),


    # -----------------------------------------------------
    # 03.5 PASSWORD CHANGE
    # -----------------------------------------------------

    path(
        "accounts/password-change/",
        auth_views.PasswordChangeView.as_view(
            template_name=(
                "registration/password_change_form.html"
            ),
            success_url="/profile/"
        ),
        name="password_change"
    ),


    # -----------------------------------------------------
    # 03.6 MAIN APPLICATION ROUTES
    # -----------------------------------------------------

    path(
        "",
        include("core.urls")
    ),

]


# =========================================================
# 04. DEVELOPMENT MEDIA FILE CONFIGURATION
# =========================================================

if settings.DEBUG:

    urlpatterns += static(
        settings.MEDIA_URL,
        document_root=settings.MEDIA_ROOT
    )


# =========================================================
# END OF PROJECT URL CONFIGURATION
# =========================================================
