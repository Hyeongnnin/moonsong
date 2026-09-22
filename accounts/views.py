# accounts/views.py
from rest_framework import generics, permissions, status
from rest_framework.views import APIView
from rest_framework.response import Response
from .serializers import SignupSerializer, UserSerializer, ProfileImageUploadSerializer, ProfileSerializer
from .models import User, PasswordResetCode
from rest_framework.parsers import MultiPartParser, FormParser
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.core.mail import send_mail
from django.conf import settings

class SignupView(generics.CreateAPIView):
    queryset = User.objects.all()
    serializer_class = SignupSerializer
    permission_classes = [permissions.AllowAny]

class MeView(generics.RetrieveAPIView):
    serializer_class = UserSerializer

    def get_object(self):
        return self.request.user


class ProfileImageUploadView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request, format=None):
        serializer = ProfileImageUploadSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        image = serializer.validated_data['image']
        user = request.user

        # 기존 이미지가 있으면 삭제(선택사항: 파일 시스템에서 삭제하고 싶다면 저장 방식에 따라 처리)
        # if user.profile_image:
        #     try:
        #         user.profile_image.delete(save=False)
        #     except Exception:
        #         pass

        user.profile_image = image
        user.save()

        # 반환할 URL
        profile_url = None
        if user.profile_image:
            profile_url = request.build_absolute_uri(user.profile_image.url)

        return Response({"profile_image_url": profile_url}, status=status.HTTP_200_OK)


class ProfileMeView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    parser_classes = [MultiPartParser, FormParser]

    def get(self, request):
        serializer = ProfileSerializer(request.user, context={'request': request})
        return Response(serializer.data)

    def put(self, request):
        return self.partial_update(request)

    def patch(self, request):
        return self.partial_update(request)

    def partial_update(self, request):
        serializer = ProfileSerializer(request.user, data=request.data, partial=True, context={'request': request})
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        serializer.save()
        return Response(serializer.data)


class ChangePasswordView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        current_password = request.data.get('current_password')
        new_password = request.data.get('new_password')
        new_password_confirm = request.data.get('new_password_confirm')

        if not current_password or not new_password or not new_password_confirm:
            return Response({'detail': '모든 비밀번호 필드를 입력하세요.'}, status=status.HTTP_400_BAD_REQUEST)

        if new_password != new_password_confirm:
            return Response({'detail': '새 비밀번호와 확인이 일치하지 않습니다.'}, status=status.HTTP_400_BAD_REQUEST)

        user = request.user
        if not user.check_password(current_password):
            return Response({'detail': '현재 비밀번호가 올바르지 않습니다.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            validate_password(new_password, user)
        except Exception as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)

        user.set_password(new_password)
        user.save()
        return Response({'detail': '비밀번호가 변경되었습니다.'})


class LogoutView(APIView):
    permission_classes = [permissions.IsAuthenticated]

    def post(self, request):
        """
        로그아웃: refresh 토큰을 블랙리스트에 추가
        simplejwt의 토큰 블랙리스트 기능을 사용하려면 설치 필요
        없으면 클라이언트에서만 토큰 삭제
        """
        try:
            # simplejwt 블랙리스트 기능 사용 시
            from rest_framework_simplejwt.tokens import RefreshToken
            
            refresh_token = request.data.get('refresh')
            if refresh_token:
                token = RefreshToken(refresh_token)
                token.blacklist()
                return Response({'detail': '로그아웃 되었습니다.'}, status=status.HTTP_200_OK)
            else:
                # refresh 토큰이 없어도 성공으로 처리 (클라이언트에서 토큰 삭제만)
                return Response({'detail': '로그아웃 되었습니다.'}, status=status.HTTP_200_OK)
        except ImportError:
            # 블랙리스트 기능이 없으면 클라이언트에서만 토큰 삭제
            return Response({'detail': '로그아웃 되었습니다.'}, status=status.HTTP_200_OK)
        except Exception as e:
            # 토큰이 유효하지 않거나 이미 블랙리스트에 있는 경우
            return Response({'detail': '로그아웃 되었습니다.'}, status=status.HTTP_200_OK)

class FindIDView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        email = request.data.get('email')
        name = request.data.get('name')

        if not email or not name:
            return Response({'detail': '이름과 이메일을 모두 입력해주세요.'}, status=status.HTTP_400_BAD_REQUEST)

        # 이름과 이메일로 사용자 찾기 (여러 명일 수 있음)
        users = User.objects.filter(nickname=name, email=email)
        if not users.exists():
            # 보안상 "정보가 없습니다"라고 하기보다 모호하게 처리하거나, 편의상 명시할 수도 있음.
            # 여기서는 편의상 명시.
            return Response({'detail': '일치하는 사용자 정보를 찾을 수 없습니다.'}, status=status.HTTP_404_NOT_FOUND)

        found_ids = []
        for user in users:
            username = user.username
            # 마스킹 처리 (앞 2글자 제외하고 * 처리, 혹은 뒤 3글자 등)
            if len(username) > 2:
                masked = username[:2] + '*' * (len(username) - 2)
            else:
                masked = username[:1] + '*'
            found_ids.append(masked)

        return Response({'ids': found_ids}, status=status.HTTP_200_OK)


class VerifyUserView(APIView):
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        username = request.data.get('username')
        email = request.data.get('email')
        name = request.data.get('name')

        if not username or not email or not name:
            return Response({'detail': '아이디, 이름, 이메일을 모두 입력해주세요.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            # 일치하는 사용자 존재 여부 확인
            user = User.objects.get(username=username, email=email, nickname=name)
            return Response({'detail': '사용자 확인 성공'}, status=status.HTTP_200_OK)
        except User.DoesNotExist:
            return Response({'detail': '일치하는 사용자 정보를 찾을 수 없습니다.'}, status=status.HTTP_404_NOT_FOUND)


class RequestPasswordResetView(APIView):
    """
    비밀번호 재설정 1단계: 본인 확인 정보(username+email+name)가 일치하면
    등록된 이메일로 6자리 인증 코드를 발송한다.

    [보안] 응답 메시지는 계정 존재 여부와 무관하게 동일하게 반환한다(사용자 열거 방지).
    실제 코드는 오직 이메일로만 전달되므로, 이 API 호출 자체만으로는 계정 정보를 얻을 수 없다.
    """
    permission_classes = [permissions.AllowAny]

    GENERIC_MESSAGE = '입력하신 정보와 일치하는 계정이 있다면 인증 코드를 이메일로 발송했습니다.'

    def post(self, request):
        username = request.data.get('username')
        email = request.data.get('email')
        name = request.data.get('name')

        if not username or not email or not name:
            return Response({'detail': '아이디, 이름, 이메일을 모두 입력해주세요.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            user = User.objects.get(username=username, email=email, nickname=name)
        except User.DoesNotExist:
            # 계정이 없어도 동일한 메시지를 반환한다.
            return Response({'detail': self.GENERIC_MESSAGE}, status=status.HTTP_200_OK)

        code = PasswordResetCode.generate_code()
        PasswordResetCode.objects.create(user=user, code=code)

        send_mail(
            subject='[근로로] 비밀번호 재설정 인증 코드',
            message=(
                f'{PasswordResetCode.CODE_TTL_MINUTES}분 이내에 아래 인증 코드를 입력해주세요.\n\n'
                f'인증 코드: {code}\n\n'
                '본인이 요청하지 않았다면 이 메일을 무시하세요.'
            ),
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[user.email],
            fail_silently=False,
        )

        return Response({'detail': self.GENERIC_MESSAGE}, status=status.HTTP_200_OK)


class ResetPasswordView(APIView):
    """
    비밀번호 재설정 2단계: 이메일로 받은 인증 코드(code)를 함께 제출해야
    실제로 비밀번호가 변경된다. code가 없거나, 만료(10분)되었거나, 이미
    사용된 코드면 거부한다.
    """
    permission_classes = [permissions.AllowAny]

    def post(self, request):
        username = request.data.get('username')
        email = request.data.get('email')
        name = request.data.get('name')
        code = request.data.get('code')
        new_password = request.data.get('new_password')
        new_password_confirm = request.data.get('new_password_confirm')

        if not all([username, email, name, code, new_password, new_password_confirm]):
            return Response({'detail': '모든 필드를 입력해주세요. (인증 코드 포함)'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            user = User.objects.get(username=username, email=email, nickname=name)
        except User.DoesNotExist:
            return Response({'detail': '일치하는 사용자 정보를 찾을 수 없습니다.'}, status=status.HTTP_404_NOT_FOUND)

        reset_code = (
            PasswordResetCode.objects
            .filter(user=user, code=code, used_at__isnull=True)
            .order_by('-created_at')
            .first()
        )
        if not reset_code or not reset_code.is_valid():
            return Response({'detail': '인증 코드가 올바르지 않거나 만료되었습니다.'}, status=status.HTTP_400_BAD_REQUEST)

        if new_password != new_password_confirm:
            return Response({'detail': '새 비밀번호가 일치하지 않습니다.'}, status=status.HTTP_400_BAD_REQUEST)

        try:
            validate_password(new_password, user)
        except Exception as e:
            return Response({'detail': str(e)}, status=status.HTTP_400_BAD_REQUEST)

        user.set_password(new_password)
        user.save()
        reset_code.mark_used()

        return Response({'detail': '비밀번호가 성공적으로 변경되었습니다. 새 비밀번호로 로그인해주세요.'}, status=status.HTTP_200_OK)
