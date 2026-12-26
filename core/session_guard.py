from datetime import timedelta
from django.conf import settings
from django.contrib.auth import logout
from django.contrib.sessions.models import Session
from django.shortcuts import render, redirect
from django.http import JsonResponse
from django.utils import timezone
from django.utils.crypto import salted_hmac
from django.utils.cache import add_never_cache_headers
from django.views.decorators.http import require_http_methods
from django.views.decorators.csrf import csrf_protect


def session_guard(get_response):

    def guard(r):

        active = r.user.is_authenticated

        launch = (
            r.method == "GET"
            and r.path == "/"
            and r.GET.get("datus_launch") == "1"
        )

        if launch and not active:
            return redirect("login")

        if active:

            r.datus_tag = salted_hmac(
                "datus.page",
                r.session.session_key,
                algorithm="sha256"
            ).hexdigest()

            h = r.headers
            site = h.get("Sec-Fetch-Site")

            direct = (
                h.get("Sec-Fetch-Mode", "navigate") == "navigate"
                and (site == "none" or not h.get("Referer"))
            )

            if (
                r.method == "GET"
                and "text/html" in h.get("Accept", "")
                and h.get("Sec-Fetch-Dest", "document")
                in ("document", "empty")
                and site not in ("same-site", "cross-site")
                and "prefetch" not in
                h.get("Sec-Purpose", "") + h.get("Purpose", "")
                and (launch or direct)
            ):

                page = render(
                    r,
                    "session_entry.html",
                    {"entry": True}
                )

                add_never_cache_headers(page)

                return page

        response = get_response(r)

        if active or r.user.is_authenticated:
            add_never_cache_headers(response)

        return response

    return guard


@require_http_methods(["GET", "POST"])
@csrf_protect
def session_state(r):

    if not r.user.is_authenticated:
        return JsonResponse({}, status=401)

    if r.headers.get("X-Datus-Page") != r.datus_tag:
        return JsonResponse({}, status=409)

    now = timezone.now()

    rows = Session.objects.filter(
        pk=r.session.session_key,
        expire_date__gt=now
    )

    if r.method == "POST":

        if r.POST.get("action") == "close":

            logout(r)

            return JsonResponse({
                "status": "signed_out"
            })

        if r.POST.get("action") != "activity":
            return JsonResponse({}, status=400)

        end = now + timedelta(
            seconds=settings.SESSION_COOKIE_AGE
        )

        rows.filter(
            expire_date__lt=end
        ).update(expire_date=end)

    end = rows.values_list(
        "expire_date",
        flat=True
    ).first()

    if not end:
        return JsonResponse({}, status=401)

    return JsonResponse({
        "remaining": int(
            (end-now).total_seconds() * 1000
        )
    })
