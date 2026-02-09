from datetime import datetime

from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer
from rest_framework_simplejwt.tokens import RefreshToken
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.utils import timezone
from .models import User, CustomerInquiry, Favorite
from apps.projects.models import Project
from apps.projects.serializers import ProjectListSerializer
from apps.units.models import UnitType, Unit
from apps.units.serializers import UnitListSerializer
from apps.core.choices import ProjectStatus, UnitStatus, UserRoles
from apps.core.serializers import AbsoluteMediaUrlMixin
from apps.developers.models import Developer


def token_expiry_info(refresh: RefreshToken) -> dict:
    """Return expiry timestamps + remaining seconds for refresh & access tokens."""
    now = timezone.now()

    refresh_exp = int(refresh["exp"])
    refresh_expires_at = datetime.fromtimestamp(refresh_exp, tz=timezone.UTC)

    access = refresh.access_token
    access_exp = int(access["exp"])
    access_expires_at = datetime.fromtimestamp(access_exp, tz=timezone.UTC)

    return {
        "access_expires_at": access_expires_at.isoformat(),
        "refresh_expires_at": refresh_expires_at.isoformat(),
        "access_expires_in": max(0, int((access_expires_at - now).total_seconds())),
        "refresh_expires_in": max(0, int((refresh_expires_at - now).total_seconds())),
    }


class UserSerializer(serializers.ModelSerializer):
    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = getattr(self, "context", {}).get("request")
        if request and isinstance(data.get("profile_image"), str) and data["profile_image"].startswith("/"):
            data["profile_image"] = request.build_absolute_uri(data["profile_image"])
        return data

    class Meta:
        model = User
        fields = [
            'id',
            'email',
            'full_name',
            'phone',
            'role',
            'profile_image',
            'is_active',
            'created_at',
            'updated_at'
        ]
        read_only_fields = ['id', 'created_at', 'updated_at', 'role']


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'}
    )
    password_confirm = serializers.CharField(
        write_only=True,
        required=True,
        style={'input_type': 'password'}
    )

    class Meta:
        model = User
        fields = [
            'email',
            'full_name',
            'phone',
            'password',
            'password_confirm',
            'profile_image'
        ]

    def validate_email(self, value):
        if User.objects.filter(email=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value.lower()

    def validate(self, attrs):
        if attrs['password'] != attrs['password_confirm']:
            raise serializers.ValidationError({
                "password": "Password fields didn't match."
            })

        # Validate password strength
        try:
            validate_password(attrs['password'])
        except ValidationError as e:
            raise serializers.ValidationError({"password": list(e.messages)})

        return attrs

    def create(self, validated_data):
        validated_data.pop('password_confirm')
        password = validated_data.pop('password')

        # Create user with Customer role by default
        user = User.objects.create_user(
            password=password,
            **validated_data
        )
        return user


class CustomTokenObtainPairSerializer(TokenObtainPairSerializer):
    @classmethod
    def get_token(cls, user):
        token = super().get_token(user)

        # Add custom claims
        token['user_id'] = user.id
        token['email'] = user.email
        token['role'] = user.role
        token['full_name'] = user.full_name

        return token

    def validate(self, attrs):
        data = super().validate(attrs)

        refresh = self.get_token(self.user)
        expiry = token_expiry_info(refresh)
        data.update(expiry)

        # Add user data to response
        request = self.context.get('request')

        profile_image_url = None
        if self.user.profile_image:
            raw_url = self.user.profile_image.url
            profile_image_url = request.build_absolute_uri(raw_url) if request else raw_url

        data['user'] = {
            'id': self.user.id,
            'email': self.user.email,
            'full_name': self.user.full_name,
            'role': self.user.role,
            'phone': self.user.phone,
            'profile_image': profile_image_url,
        }

        return data


class CustomerInquirySerializer(serializers.ModelSerializer):
    customer_id = serializers.IntegerField(source='customer.id', read_only=True)
    interested_in_name_en = serializers.CharField(source='interested_in.name_en', read_only=True)
    interested_in_name_ar = serializers.CharField(source='interested_in.name_ar', read_only=True)
    interested_in = serializers.PrimaryKeyRelatedField(
        queryset=UnitType.objects.all(),
        required=True,
    )
    project = serializers.PrimaryKeyRelatedField(
        queryset=Project.objects.all(),
        required=False,
        allow_null=True,
    )

    class Meta:
        model = CustomerInquiry
        fields = [
            'id',
            'customer_id',
            'phone',
            'message',
            'interested_in',
            'interested_in_name_en',
            'interested_in_name_ar',
            'project',
            'unit_id',
            'is_contacted',
            'created_at',
        ]
        read_only_fields = ['id', 'customer_id', 'created_at', 'is_contacted']

    def validate(self, attrs):
        if not attrs.get('interested_in'):
            raise serializers.ValidationError({'interested_in': 'This field is required.'})

        project = attrs.get('project')
        unit_id = attrs.get('unit_id')
        if not project and not unit_id:
            raise serializers.ValidationError(
                'Provide project and/or unit_id.'
            )
        return attrs

    def create(self, validated_data):
        customer = validated_data.pop('customer', None)
        if customer is None:
            request = self.context.get('request')
            if request is None or request.user is None or not request.user.is_authenticated:
                raise serializers.ValidationError({'customer': 'Authenticated user is required.'})
            customer = request.user

        return CustomerInquiry.objects.create(customer=customer, **validated_data)


class CustomerInquiryContactSerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomerInquiry
        fields = ['is_contacted']


class FavoriteListSerializer(serializers.ModelSerializer):
    item_type = serializers.SerializerMethodField()
    project = ProjectListSerializer(read_only=True)
    unit = UnitListSerializer(read_only=True)

    class Meta:
        model = Favorite
        fields = [
            "id",
            "item_type",
            "project",
            "unit",
            "created_at",
        ]

    def get_item_type(self, obj) -> str:
        return "project" if obj.project_id else "unit"


class FavoriteCreateSerializer(serializers.ModelSerializer):
    project = serializers.PrimaryKeyRelatedField(
        queryset=Project.objects.all(),
        required=False,
        allow_null=True,
    )
    unit = serializers.PrimaryKeyRelatedField(
        queryset=Unit.objects.all(),
        required=False,
        allow_null=True,
    )

    class Meta:
        model = Favorite
        fields = [
            "id",
            "project",
            "unit",
            "created_at",
        ]
        read_only_fields = ["id", "created_at"]

    def validate(self, attrs):
        project = attrs.get("project")
        unit = attrs.get("unit")

        if project and unit:
            raise serializers.ValidationError(
                "Provide only one target: project or unit."
            )
        if not project and not unit:
            raise serializers.ValidationError(
                "Provide a project or unit to favorite."
            )

        if project:
            if project.status != ProjectStatus.APPROVED or not project.is_active:
                raise serializers.ValidationError({"project": "Project must be approved and active."})

        if unit:
            if unit.status != UnitStatus.APPROVED or not unit.is_active:
                raise serializers.ValidationError({"unit": "Unit must be approved and active."})

        return attrs

    def create(self, validated_data):
        request = self.context.get("request")
        user = getattr(request, "user", None)
        project = validated_data.get("project")
        unit = validated_data.get("unit")

        favorite, _created = Favorite.objects.get_or_create(
            user=user,
            project=project,
            unit=unit,
        )
        return favorite


class CompareProjectsRequestSerializer(serializers.Serializer):
    left_id = serializers.IntegerField()
    right_id = serializers.IntegerField()

    def validate(self, attrs):
        if attrs.get("left_id") == attrs.get("right_id"):
            raise serializers.ValidationError("IDs must be different.")
        return attrs


class CompareUnitsRequestSerializer(serializers.Serializer):
    left_id = serializers.IntegerField()
    right_id = serializers.IntegerField()

    def validate(self, attrs):
        if attrs.get("left_id") == attrs.get("right_id"):
            raise serializers.ValidationError("IDs must be different.")
        return attrs


class CompareProjectSerializer(AbsoluteMediaUrlMixin, serializers.ModelSerializer):
    media_fields = ("cover_image",)

    developer_name_en = serializers.CharField(source="developer.name_en", read_only=True)
    developer_name_ar = serializers.CharField(source="developer.name_ar", read_only=True)
    country_name_en = serializers.CharField(source="country.name_en", read_only=True)
    country_name_ar = serializers.CharField(source="country.name_ar", read_only=True)
    city_name_en = serializers.CharField(source="city.name_en", read_only=True)
    city_name_ar = serializers.CharField(source="city.name_ar", read_only=True)
    features = serializers.SerializerMethodField()

    class Meta:
        model = Project
        fields = [
            "id",
            "developer",
            "developer_name_en",
            "developer_name_ar",
            "country",
            "country_name_en",
            "country_name_ar",
            "city",
            "city_name_en",
            "city_name_ar",
            "title_en",
            "title_ar",
            "badge_en",
            "badge_ar",
            "location_text",
            "starting_price",
            "cover_image",
            "map_location",
            "features",
        ]

    def get_features(self, obj: Project) -> list[dict]:
        return [
            {
                "id": feature.id,
                "name_en": feature.name_en,
                "name_ar": feature.name_ar,
            }
            for feature in obj.features.all()
        ]


class CompareUnitSerializer(AbsoluteMediaUrlMixin, serializers.ModelSerializer):
    media_fields = ("cover_image",)

    project_name_en = serializers.CharField(source="project.title_en", read_only=True)
    project_name_ar = serializers.CharField(source="project.title_ar", read_only=True)
    developer_name_en = serializers.CharField(source="developer.name_en", read_only=True)
    developer_name_ar = serializers.CharField(source="developer.name_ar", read_only=True)
    unit_type_name_en = serializers.CharField(source="unit_type.name_en", read_only=True)
    unit_type_name_ar = serializers.CharField(source="unit_type.name_ar", read_only=True)
    features = serializers.SerializerMethodField()

    class Meta:
        model = Unit
        fields = [
            "id",
            "project",
            "project_name_en",
            "project_name_ar",
            "developer",
            "developer_name_en",
            "developer_name_ar",
            "unit_type",
            "unit_type_name_en",
            "unit_type_name_ar",
            "is_resale",
            "purchase_type",
            "title_en",
            "title_ar",
            "area_sqm",
            "bedrooms",
            "bathrooms",
            "parking_slots",
            "original_price",
            "has_offer",
            "offer_percentage",
            "offer_price",
            "down_payment",
            "installment",
            "maintenance",
            "finishing_status",
            "delivery_year",
            "delivery_type",
            "cover_image",
            "video_url",
            "features",
        ]

    def get_features(self, obj: Unit) -> list[dict]:
        return [
            {
                "id": feature.id,
                "name_en": feature.name_en,
                "name_ar": feature.name_ar,
            }
            for feature in obj.features.all()
        ]


class CompareProjectsResponseSerializer(serializers.Serializer):
    left = CompareProjectSerializer()
    right = CompareProjectSerializer()


class CompareUnitsResponseSerializer(serializers.Serializer):
    left = CompareUnitSerializer()
    right = CompareUnitSerializer()


class AdminUserSerializer(serializers.ModelSerializer):
    developer_id = serializers.IntegerField(source='developer.id', read_only=True)
    developer_name_en = serializers.CharField(source='developer.name_en', read_only=True)
    developer_name_ar = serializers.CharField(source='developer.name_ar', read_only=True)
    developer_logo = serializers.ImageField(source='developer.logo', read_only=True)

    def to_representation(self, instance):
        data = super().to_representation(instance)
        request = getattr(self, 'context', {}).get('request')
        if request:
            if isinstance(data.get('profile_image'), str) and data['profile_image'].startswith('/'):
                data['profile_image'] = request.build_absolute_uri(data['profile_image'])
            if isinstance(data.get('developer_logo'), str) and data['developer_logo'].startswith('/'):
                data['developer_logo'] = request.build_absolute_uri(data['developer_logo'])
        return data

    class Meta:
        model = User
        fields = [
            'id',
            'email',
            'full_name',
            'phone',
            'role',
            'developer_id',
            'developer_name_en',
            'developer_name_ar',
            'developer_logo',
            'profile_image',
            'is_active',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']


class AdminUserCreateSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=True, style={'input_type': 'password'})
    password_confirm = serializers.CharField(write_only=True, required=True, style={'input_type': 'password'})
    developer_id = serializers.PrimaryKeyRelatedField(
        source='developer',
        queryset=Developer.objects.all(),
        required=False,
        allow_null=True,
    )

    class Meta:
        model = User
        fields = [
            'id',
            'email',
            'full_name',
            'phone',
            'role',
            'developer_id',
            'profile_image',
            'is_active',
            'password',
            'password_confirm',
            'created_at',
            'updated_at',
        ]
        read_only_fields = ['id', 'created_at', 'updated_at']

    def validate_email(self, value):
        value = value.lower()
        if User.objects.filter(email=value).exists():
            raise serializers.ValidationError('A user with this email already exists.')
        return value

    def validate(self, attrs):
        if attrs.get('password') != attrs.get('password_confirm'):
            raise serializers.ValidationError({'password': "Password fields didn't match."})

        try:
            validate_password(attrs['password'])
        except ValidationError as e:
            raise serializers.ValidationError({'password': list(e.messages)})

        role = attrs.get('role')
        developer = attrs.get('developer')
        if role == UserRoles.DEVELOPER and developer is None:
            raise serializers.ValidationError({'developer_id': 'Developer is required when role is developer.'})
        if role != UserRoles.DEVELOPER:
            attrs['developer'] = None

        return attrs

    def create(self, validated_data):
        validated_data.pop('password_confirm', None)
        password = validated_data.pop('password')
        user = User.objects.create_user(password=password, **validated_data)
        return user


class AdminUserUpdateSerializer(serializers.ModelSerializer):
    developer_id = serializers.PrimaryKeyRelatedField(
        source='developer',
        queryset=Developer.objects.all(),
        required=False,
        allow_null=True,
    )
    new_password = serializers.CharField(write_only=True, required=False, style={'input_type': 'password'})
    new_password_confirm = serializers.CharField(write_only=True, required=False, style={'input_type': 'password'})

    class Meta:
        model = User
        fields = [
            'full_name',
            'phone',
            'role',
            'developer_id',
            'profile_image',
            'is_active',
            'new_password',
            'new_password_confirm',
        ]

    def validate(self, attrs):
        new_password = attrs.get('new_password')
        new_password_confirm = attrs.get('new_password_confirm')

        if (new_password and not new_password_confirm) or (new_password_confirm and not new_password):
            raise serializers.ValidationError({'new_password': 'Provide new_password and new_password_confirm.'})

        if new_password:
            if new_password != new_password_confirm:
                raise serializers.ValidationError({'new_password': "Password fields didn't match."})
            try:
                validate_password(new_password)
            except ValidationError as e:
                raise serializers.ValidationError({'new_password': list(e.messages)})

        # Role/developer relationship enforcement
        role = attrs.get('role', getattr(self.instance, 'role', None))
        developer = attrs.get('developer', getattr(self.instance, 'developer', None))

        if role == UserRoles.DEVELOPER and developer is None:
            raise serializers.ValidationError({'developer_id': 'Developer is required when role is developer.'})

        if role != UserRoles.DEVELOPER:
            attrs['developer'] = None

        return attrs

    def update(self, instance, validated_data):
        new_password = validated_data.pop('new_password', None)
        validated_data.pop('new_password_confirm', None)

        for attr, value in validated_data.items():
            setattr(instance, attr, value)

        if new_password:
            instance.set_password(new_password)

        instance.save()
        return instance
