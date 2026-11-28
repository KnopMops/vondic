"""Django HTML-представление экрана согласия OAuth 2.0 (с автоэкранированием шаблона)."""
from __future__ import annotations

from urllib.parse import urlencode

from django.http import HttpRequest, HttpResponse, HttpResponseBadRequest, HttpResponseRedirect
from django.shortcuts import render

from apps.oauth.models import OAuthClient


def authorize_consent_view(request: HttpRequest) -> HttpResponse:
    """GET /oauth/authorize — безопасный экран согласия на Django Templates."""
    client_id = (request.GET.get("client_id") or "").strip()
    redirect_uri = (request.GET.get("redirect_uri") or "").strip()
    scope = (request.GET.get("scope") or "openid profile").strip()
    state = (request.GET.get("state") or "").strip()
    code_challenge = (request.GET.get("code_challenge") or "").strip()
    code_challenge_method = (request.GET.get("code_challenge_method") or "S256").strip()
    nonce = (request.GET.get("nonce") or "").strip()

    client = OAuthClient.objects.filter(client_id=client_id, is_active=1).first()
    if not client:
        return HttpResponseBadRequest("Неизвестный или неактивный client_id")
    if not client.validate_redirect_uri(redirect_uri):
        return HttpResponseBadRequest("Недопустимый redirect_uri")

    if request.method == "POST":
        decision = request.POST.get("decision")
        if decision != "allow":
            params = {"error": "access_denied"}
            if state:
                params["state"] = state
            sep = "&" if "?" in redirect_uri else "?"
            return HttpResponseRedirect(f"{redirect_uri}{sep}{urlencode(params)}")

    return render(
        request,
        "oauth/consent.html",
        {
            "client_name": client.name,
            "client_description": client.get_public_description(),
            "client_id": client.client_id,
            "redirect_uri": redirect_uri,
            "scopes": [s for s in scope.split() if s],
            "scope_raw": scope,
            "state": state,
            "code_challenge": code_challenge,
            "code_challenge_method": code_challenge_method,
            "nonce": nonce,
        },
    )
