from django.contrib.auth import get_user_model
from drf_spectacular.utils import extend_schema
from drf_spectacular.types import OpenApiTypes
from rest_framework import generics, status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView

from .serializers import (
    ChangePasswordSerializer,
    EmailTokenObtainPairSerializer,
    RegisterSerializer,
    SocialAuthSerializer,
    UserSerializer,
)
from .services import (
    get_or_create_social_user,
    verify_google_token,
    verify_microsoft_token,
)

User = get_user_model()


def _tokens_for_user(user):
    refresh = RefreshToken.for_user(user)
    return {"refresh": str(refresh), "access": str(refresh.access_token)}


class RegisterView(generics.CreateAPIView):
    """Register a new user with email and password."""

    queryset = User.objects.all()
    serializer_class = RegisterSerializer
    permission_classes = [AllowAny]
    throttle_scope = "auth"

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()

        return Response(
            {"user": UserSerializer(user).data, **_tokens_for_user(user)},
            status=status.HTTP_201_CREATED,
        )


class EmailLoginView(TokenObtainPairView):
    """Login with email and password, returns JWT access/refresh tokens."""

    serializer_class = EmailTokenObtainPairSerializer
    throttle_scope = "auth"


class GoogleLoginView(APIView):
    """
    Exchange a Google ID token for platform JWT tokens.
    The client obtains the ID token via Google Sign-In on the frontend.
    """

    permission_classes = [AllowAny]
    throttle_scope = "auth"

    @extend_schema(request=SocialAuthSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request):
        serializer = SocialAuthSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        profile = verify_google_token(serializer.validated_data["token"])
        user, created = get_or_create_social_user("google", profile)

        return Response(
            {
                "user": UserSerializer(user).data,
                "created": created,
                **_tokens_for_user(user),
            },
            status=status.HTTP_200_OK,
        )


class MicrosoftLoginView(APIView):
    """
    Exchange a Microsoft Graph access token for platform JWT tokens.
    The client obtains the access token via MSAL on the frontend.
    """

    permission_classes = [AllowAny]
    throttle_scope = "auth"

    @extend_schema(request=SocialAuthSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request):
        serializer = SocialAuthSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        profile = verify_microsoft_token(serializer.validated_data["token"])
        user, created = get_or_create_social_user("microsoft", profile)

        return Response(
            {
                "user": UserSerializer(user).data,
                "created": created,
                **_tokens_for_user(user),
            },
            status=status.HTTP_200_OK,
        )


class MeView(generics.RetrieveUpdateAPIView):
    """Retrieve or update the authenticated user's profile."""

    serializer_class = UserSerializer
    permission_classes = [IsAuthenticated]

    def get_object(self):
        return self.request.user


class ChangePasswordView(APIView):
    """Change the authenticated user's password."""

    permission_classes = [IsAuthenticated]

    @extend_schema(request=ChangePasswordSerializer, responses={200: OpenApiTypes.OBJECT})
    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        user = request.user
        if not user.has_usable_password() or not user.check_password(
            serializer.validated_data["old_password"]
        ):
            return Response(
                {"old_password": "Incorrect password."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        user.set_password(serializer.validated_data["new_password"])
        user.save(update_fields=["password"])
        return Response({"detail": "Password updated successfully."})
