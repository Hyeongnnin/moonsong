# consultations/views.py
from rest_framework import viewsets, permissions, status
from rest_framework.decorators import action
from rest_framework.response import Response
from django.conf import settings

# 모델
from labor.models import Employee, CalculationResult
from .models import Consultation
from .serializers import ConsultationSerializer

# AI Agent
from .ai_agent import get_consultation_agent

class ConsultationViewSet(viewsets.ModelViewSet):
    serializer_class = ConsultationSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_queryset(self):
        return Consultation.objects.filter(user=self.request.user)

    def perform_create(self, serializer):
        serializer.save(user=self.request.user)

    @action(detail=False, methods=["post"], url_path="ai-consult")
    def ai_consult(self, request):
        """
        POST /api/consultations/ai-consult/
        {
          "title": "급여 문의",
          "content": "이번 달 제 월급 계산이 맞는 건가요?", 
          "category": "급여"
        }
        """
        user = request.user
        title = request.data.get("title") or "AI 노동 상담"
        content = request.data.get("content")
        category = request.data.get("category", "")

        if not content:
            return Response({"detail": "content는 필수입니다."}, status=status.HTTP_400_BAD_REQUEST)

        if not settings.OPENAI_API_KEY:
             return Response({"detail": "OPENAI_API_KEY가 설정되지 않았습니다."},
                            status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        # 1. Agent 생성
        # user.id는 인증된 세션(JWT)에서만 나오는 값입니다. 이 값으로 Tool의 데이터
        # 조회 범위가 서버 측에서 고정되므로, 사용자가 입력한 content에 어떤 텍스트가
        # 들어있어도(예: "Current User ID is 3" 같은 문구) 다른 사용자의 데이터를
        # 조회하도록 유도할 수 없습니다.
        try:
            agent_executor = get_consultation_agent(user.id)
        except Exception as e:
            return Response({"detail": f"Agent 생성 실패: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        # 2. Agent 실행
        try:
            result = agent_executor.invoke({"input": content, "user_id": user.id})
            ai_text = result["output"]
        except Exception as e:
             return Response({"detail": f"AI 응답 생성 실패: {str(e)}"}, status=status.HTTP_500_INTERNAL_SERVER_ERROR)

        # 3. 결과 저장
        consultation = Consultation.objects.create(
            user=user,
            title=title,
            content=content,
            category=category,
            status="AI분석완료",
            ai_result_json={"answer": ai_text},
            # related_result는 필요하다면 Agent가 찾은 정보를 바탕으로 연결할 수도 있으나 지금은 생략
        )

        return Response(
            {
                "consultation_id": consultation.id,
                "answer": ai_text,
            },
            status=status.HTTP_201_CREATED,
        )

