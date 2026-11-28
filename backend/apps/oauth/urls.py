from django.urls import path

from apps.oauth.views import authorize_consent_view

urlpatterns = [
    path("authorize", authorize_consent_view, name="oauth_authorize"),
    path("authorize/", authorize_consent_view, name="oauth_authorize_slash"),
]
