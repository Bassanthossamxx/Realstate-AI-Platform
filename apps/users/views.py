from rest_framework import generics, status
from rest_framework.response import Response
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView
from rest_framework_simplejwt.tokens import RefreshToken
from drf_spectacular.utils import extend_schema, extend_schema_view
from django.shortcuts import get_object_or_404
from apps.core.permissions import IsCustomer, IsStaffOrHigher
from apps.core.choices import EntityType, EventType, ProjectStatus, UnitStatus
from apps.systems.utils import log_event
from apps.projects.models import Project
from apps.units.models import Unit
from .serializers import (
    UserSerializer,
    RegisterSerializer,
    CustomTokenObtainPairSerializer,
    CustomerInquirySerializer,
    CustomerInquiryContactSerializer,
    FavoriteCreateSerializer,
    FavoriteListSerializer,
    CompareProjectsRequestSerializer,
    CompareUnitsRequestSerializer,
    CompareProjectSerializer,
    CompareUnitSerializer,
    CompareProjectsResponseSerializer,
    CompareUnitsResponseSerializer,
    token_expiry_info,
)
from .models import User, CustomerInquiry, Favorite


class RegisterView(generics.CreateAPIView):
    """
    Register a new user account.
    Creates a new user with Customer role by default.
    """
    queryset = User.objects.all()
    permission_classes = [AllowAny]
    serializer_class = RegisterSerializer

    def post(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()

        refresh = RefreshToken.for_user(user)
        expiry = token_expiry_info(refresh)
        
        return Response({
            'message': 'User registered successfully',
            'user': UserSerializer(user, context={'request': request}).data,
            'refresh': str(refresh),
            'access': str(refresh.access_token),
            **expiry,
        }, status=status.HTTP_201_CREATED)


RegisterView = extend_schema_view(
    post=extend_schema(tags=['Auth - Website/App'], summary='Register (public)'),
)(RegisterView)


class LoginView(TokenObtainPairView):
    """
    Login with email and password.
    Returns access and refresh tokens with user data and role.
    """
    serializer_class = CustomTokenObtainPairSerializer
    permission_classes = [AllowAny]


LoginView = extend_schema_view(
    post=extend_schema(tags=['Auth - Website/App', 'Auth - Developer Portal'], summary='Login (public)'),
)(LoginView)


TokenRefreshView = extend_schema_view(
    post=extend_schema(tags=['Auth - Website/App', 'Auth - Developer Portal'], summary='Refresh access token (public)'),
)(TokenRefreshView)


class LogoutView(APIView):
    """
    Logout the current user by blacklisting the refresh token.
    """
    permission_classes = [IsAuthenticated]
    def post(self, request):
        try:
            refresh_token = request.data.get('refresh')
            if not refresh_token:
                return Response(
                    {'error': 'Refresh token is required'},
                    status=status.HTTP_400_BAD_REQUEST
                )
            
            token = RefreshToken(refresh_token)
            token.blacklist()
            
            return Response(
                {'message': 'Successfully logged out'},
                status=status.HTTP_205_RESET_CONTENT
            )
        except Exception as e:
            return Response(
                {'error': str(e)},
                status=status.HTTP_400_BAD_REQUEST
            )


LogoutView = extend_schema_view(
    post=extend_schema(tags=['Auth - Website/App', 'Auth - Developer Portal'], summary='Logout (blacklist refresh token)'),
)(LogoutView)


class MeView(generics.RetrieveUpdateAPIView):
    """
    Get or update current user profile.
    """
    serializer_class = UserSerializer
    permission_classes = [IsAuthenticated]

    def get_object(self):
        return self.request.user

    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)
    
    def patch(self, request, *args, **kwargs):
        return super().patch(request, *args, **kwargs)

    def put(self, request, *args, **kwargs):
        return super().put(request, *args, **kwargs)


MeView = extend_schema_view(
    get=extend_schema(tags=['Auth - Website/App', 'Auth - Developer Portal'], summary='Get current user (me)'),
    patch=extend_schema(tags=['Auth - Website/App', 'Auth - Developer Portal'], summary='Update current user (me)'),
    put=extend_schema(tags=['Auth - Website/App', 'Auth - Developer Portal'], summary='Update current user (me) - full'),
)(MeView)


class CustomerInquiryListCreateView(generics.ListCreateAPIView):
    queryset = CustomerInquiry.objects.select_related('customer', 'project').all()
    serializer_class = CustomerInquirySerializer

    def get_permissions(self):
        if self.request.method in ['GET', 'HEAD', 'OPTIONS']:
            return [IsStaffOrHigher()]
        if self.request.method == 'POST':
            return [IsCustomer()]
        return []

    def perform_create(self, serializer):
        inquiry = serializer.save(customer=self.request.user)
        log_event(
            user=getattr(self.request, "user", None),
            ip_address=self.request.META.get("REMOTE_ADDR", ""),
            user_agent=self.request.META.get("HTTP_USER_AGENT", ""),
            event_type=EventType.INQUIRY,
            entity_type=EntityType.PROJECT if inquiry.project_id else EntityType.UNIT,
            entity_id=inquiry.project_id or inquiry.unit_id,
            metadata={"inquiry_id": inquiry.id},
        )


CustomerInquiryListCreateView = extend_schema_view(
    get=extend_schema(tags=['Dashboard - Customer'], summary='List customer inquiries (staff+)'),
    post=extend_schema(tags=['Website/App - Customer'], summary='Create inquiry (customer)'),
)(CustomerInquiryListCreateView)


class CustomerInquiryContactUpdateView(generics.UpdateAPIView):
    queryset = CustomerInquiry.objects.all()
    serializer_class = CustomerInquiryContactSerializer
    http_method_names = ['patch', 'options', 'head']

    def get_permissions(self):
        return [IsStaffOrHigher()]


CustomerInquiryContactUpdateView = extend_schema_view(
    patch=extend_schema(tags=['Dashboard - Customer'], summary='Mark inquiry contacted (staff+)'),
)(CustomerInquiryContactUpdateView)


class FavoriteListCreateView(generics.ListCreateAPIView):
    def get_queryset(self):
        return (
            Favorite.objects.filter(user=self.request.user)
            .select_related(
                "project",
                "project__developer",
                "unit",
                "unit__project",
                "unit__developer",
            )
            .order_by("-created_at")
        )

    def get_permissions(self):
        return [IsCustomer()]

    def get_serializer_class(self):
        if self.request.method in ["GET", "HEAD", "OPTIONS"]:
            return FavoriteListSerializer
        return FavoriteCreateSerializer

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        favorite = serializer.save()

        response_serializer = FavoriteListSerializer(
            favorite,
            context={"request": request},
        )
        entity_type = EntityType.PROJECT if favorite.project_id else EntityType.UNIT
        entity_id = favorite.project_id or favorite.unit_id
        log_event(
            user=getattr(request, "user", None),
            ip_address=request.META.get("REMOTE_ADDR", ""),
            user_agent=request.META.get("HTTP_USER_AGENT", ""),
            event_type=EventType.FAVORITE_ADD,
            entity_type=entity_type,
            entity_id=entity_id,
        )
        return Response(response_serializer.data, status=status.HTTP_201_CREATED)


FavoriteListCreateView = extend_schema_view(
    get=extend_schema(
        tags=['Website/App - Customer'],
        summary='List favorites (customer)',
        description='Returns favorites with project/unit payloads matching the project/unit list',
    ),
    post=extend_schema(
        tags=['Website/App - Customer'],
        summary='Add favorite (customer)',
        description='Returns the created favorite with project/unit payloads matching the list',
    ),
)(FavoriteListCreateView)


class FavoriteDestroyView(generics.DestroyAPIView):
    def get_queryset(self):
        return Favorite.objects.filter(user=self.request.user)

    def get_permissions(self):
        return [IsCustomer()]

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        entity_type = EntityType.PROJECT if instance.project_id else EntityType.UNIT
        entity_id = instance.project_id or instance.unit_id
        response = super().destroy(request, *args, **kwargs)
        log_event(
            user=getattr(request, "user", None),
            ip_address=request.META.get("REMOTE_ADDR", ""),
            user_agent=request.META.get("HTTP_USER_AGENT", ""),
            event_type=EventType.FAVORITE_REMOVE,
            entity_type=entity_type,
            entity_id=entity_id,
        )
        return response


FavoriteDestroyView = extend_schema_view(
    delete=extend_schema(tags=['Website/App - Customer'], summary='Remove favorite (customer)'),
)(FavoriteDestroyView)


class CompareProjectsView(APIView):
    def get_permissions(self):
        return [IsCustomer()]

    def post(self, request):
        serializer = CompareProjectsRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        left_id = serializer.validated_data["left_id"]
        right_id = serializer.validated_data["right_id"]

        base_qs = (
            Project.objects.select_related("developer", "country", "city")
            .prefetch_related("features")
        )
        left = get_object_or_404(
            base_qs,
            id=left_id,
            status=ProjectStatus.APPROVED,
            is_active=True,
        )
        right = get_object_or_404(
            base_qs,
            id=right_id,
            status=ProjectStatus.APPROVED,
            is_active=True,
        )

        log_event(
            user=getattr(request, "user", None),
            ip_address=request.META.get("REMOTE_ADDR", ""),
            user_agent=request.META.get("HTTP_USER_AGENT", ""),
            event_type=EventType.COMPARE,
            entity_type=EntityType.PROJECT,
            metadata={"left_id": left_id, "right_id": right_id},
        )

        return Response(
            {
                "left": CompareProjectSerializer(left, context={"request": request}).data,
                "right": CompareProjectSerializer(right, context={"request": request}).data,
            }
        )


CompareProjectsView = extend_schema_view(
    post=extend_schema(
        tags=['Website/App - Customer'],
        summary='Compare two projects (customer)',
        description='Compare two approved and active projects using project IDs.',
        request=CompareProjectsRequestSerializer,
        responses=CompareProjectsResponseSerializer,
    ),
)(CompareProjectsView)


class CompareUnitsView(APIView):
    def get_permissions(self):
        return [IsCustomer()]

    def post(self, request):
        serializer = CompareUnitsRequestSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)

        left_id = serializer.validated_data["left_id"]
        right_id = serializer.validated_data["right_id"]

        base_qs = (
            Unit.objects.select_related("developer", "project", "unit_type")
            .prefetch_related("features")
        )
        left = get_object_or_404(
            base_qs,
            id=left_id,
            status=UnitStatus.APPROVED,
            is_active=True,
        )
        right = get_object_or_404(
            base_qs,
            id=right_id,
            status=UnitStatus.APPROVED,
            is_active=True,
        )

        log_event(
            user=getattr(request, "user", None),
            ip_address=request.META.get("REMOTE_ADDR", ""),
            user_agent=request.META.get("HTTP_USER_AGENT", ""),
            event_type=EventType.COMPARE,
            entity_type=EntityType.UNIT,
            metadata={"left_id": left_id, "right_id": right_id},
        )

        return Response(
            {
                "left": CompareUnitSerializer(left, context={"request": request}).data,
                "right": CompareUnitSerializer(right, context={"request": request}).data,
            }
        )


CompareUnitsView = extend_schema_view(
    post=extend_schema(
        tags=['Website/App - Customer'],
        summary='Compare two units (customer)',
        description='Compare two approved and active units using unit IDs.',
        request=CompareUnitsRequestSerializer,
        responses=CompareUnitsResponseSerializer,
    ),
)(CompareUnitsView)

