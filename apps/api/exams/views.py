"""Catalogue public limité et tentatives privées protégées par la session Django."""

from django.db.models import Count, OuterRef, Subquery, Sum
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema, OpenApiParameter
from rest_framework import generics, status
from rest_framework.exceptions import ValidationError
from rest_framework.pagination import LimitOffsetPagination
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle
from rest_framework.views import APIView
from .models import Exam, Attempt
from .serializers import (
    ExamListSerializer,
    QuestionPublicSerializer,
    SaveAnswerSerializer,
    AttemptSerializer,
    AttemptReadSerializer,
    SaveAnswerResponseSerializer,
    ResultSerializer,
)
from .services import expire_overdue, save_answer, start_attempt, submit_attempt, get_attempt
from .estimate import qcm_estimate
from accounts.models import StudentProfile
from accounts.permissions import VerifiedEmail


class CataloguePagination(LimitOffsetPagination):
    default_limit = 50
    max_limit = 100


class StartThrottle(UserRateThrottle):
    scope = "exam_start"
    rate = "30/hour"


class WriteThrottle(UserRateThrottle):
    scope = "exam_write"
    rate = "120/minute"


@extend_schema(
    parameters=[OpenApiParameter("skill", str, enum=["reading", "listening"])]
)
class ExamListView(generics.ListAPIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    serializer_class = ExamListSerializer
    pagination_class = CataloguePagination
    queryset = Exam.objects.filter(is_published=True).annotate(
        question_count=Count("questions"), total_points=Sum("questions__points")
    )

    def get_queryset(self):
        queryset = super().get_queryset()
        skill = self.request.query_params.get("skill")
        if skill:
            if skill not in Exam.Skill.values:
                raise ValidationError({"skill": "Compétence inconnue."})
            queryset = queryset.filter(skill=skill)
        # Ordre explicite : Django ignore l’ordre par défaut du modèle quand la requête regroupe (Count, Sum).
        return queryset.order_by("slug", "-version")


class ExamDetailView(generics.RetrieveAPIView):
    permission_classes = [AllowAny]
    authentication_classes = []
    serializer_class = ExamListSerializer
    lookup_url_kwarg = "exam_id"
    queryset = Exam.objects.filter(is_published=True).annotate(
        question_count=Count("questions"), total_points=Sum("questions__points")
    )


class StartAttemptView(APIView):
    permission_classes = [IsAuthenticated, VerifiedEmail]
    throttle_classes = [StartThrottle]

    @extend_schema(request=None, responses={200: AttemptSerializer, 201: AttemptSerializer})
    def post(self, request, exam_id):
        if request.data:
            raise ValidationError("Le délai et l’examen sont définis par le serveur.")
        exam = get_object_or_404(Exam.objects.filter(is_published=True), pk=exam_id)
        # Séance de la même série encore ouverte : on la reprend (200) au lieu d’en ouvrir une autre (201).
        attempt, created = start_attempt(user=request.user, exam=exam)
        return Response(AttemptSerializer(attempt).data, status=status.HTTP_201_CREATED if created else status.HTTP_200_OK)


class AttemptView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses=AttemptReadSerializer)
    def get(self, request, attempt_id):
        attempt = get_attempt(attempt_id=attempt_id, user=request.user)
        payload = AttemptSerializer(attempt).data
        # Séance d’un Examen TCF en cours : à la fin, retour à l’examen au lieu du corrigé.
        from pedagogy.mock_exam import unfinished_run_of
        payload["mock_exam_run"] = unfinished_run_of(attempt)
        payload["server_now"] = timezone.now().isoformat()
        payload["answers"] = list(attempt.answers.values("question_id", "choice_id"))
        if attempt.status == Attempt.Status.ACTIVE:
            payload["questions"] = QuestionPublicSerializer(
                attempt.exam.questions.prefetch_related("choices"), many=True
            ).data
            if attempt.exam.skill == "listening":
                from pedagogy.listening import decorate_questions
                payload["questions"] = decorate_questions(attempt, payload["questions"])
        return Response(payload)


class SaveAnswerView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [WriteThrottle]

    @extend_schema(request=SaveAnswerSerializer, responses=SaveAnswerResponseSerializer)
    def put(self, request, attempt_id):
        serializer = SaveAnswerSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        answer = save_answer(
            attempt_id=attempt_id, user=request.user, **serializer.validated_data
        )
        return Response(
            {
                "question_id": str(answer.question_id),
                "choice_id": str(answer.choice_id),
                "saved": True,
                "correct": live_verdict(answer, request.user),
            }
        )


def live_verdict(answer, user):
    """Verdict sur le seul choix envoyé, sans révéler la bonne réponse.

    Le réglage du profil décide pour toutes les séries : le désactiver remet l’étudiant
    en conditions d’examen, où rien n’est révélé avant la fin.
    """
    from pedagogy.mock_exam import in_unfinished_run
    attempt_id = getattr(answer, "attempt_id", None)
    if attempt_id and in_unfinished_run(attempt=attempt_id):  # Examen TCF : rien n’est révélé avant le bilan
        return None
    profile = StudentProfile.objects.filter(user=user).first()
    if profile is not None and not profile.live_correction:
        return None
    return answer.choice.is_correct


def result_payload(attempt: Attempt) -> dict:
    score = attempt.correct_count if attempt.score is None else attempt.score
    max_score = attempt.question_count if attempt.max_score is None else attempt.max_score
    estimate = qcm_estimate(attempt.exam.skill, score, max_score) or {}
    return {
        "attempt_id": str(attempt.pk),
        "status": attempt.status,
        "correct_count": attempt.correct_count,
        "question_count": attempt.question_count,
        "percentage": round(100 * attempt.correct_count / attempt.question_count, 1),
        # Tentatives antérieures au barème : un point par bonne réponse.
        "score": score,
        "max_score": max_score,
        # Estimation sur le barème du TCF Canada (score sur 699, niveau CECR, NCLC d’IRCC) : non officielle.
        "tcf_score": estimate.get("tcf_score"),
        "level": estimate.get("level"),
        "nclc": estimate.get("nclc"),
        "official": False,
        "disclaimer": "Estimation non officielle d’après le barème du TCF Canada : niveau et NCLC indicatifs.",
    }


class SubmitAttemptView(APIView):
    permission_classes = [IsAuthenticated]
    throttle_classes = [WriteThrottle]

    @extend_schema(request=None, responses=ResultSerializer)
    def post(self, request, attempt_id):
        attempt = submit_attempt(attempt_id=attempt_id, user=request.user)
        return Response(result_payload(attempt))


class AttemptResultsView(APIView):
    permission_classes = [IsAuthenticated]

    @extend_schema(responses={200: ResultSerializer, 409: None})
    def get(self, request, attempt_id):
        attempt = get_attempt(attempt_id=attempt_id, user=request.user)
        if attempt.status != Attempt.Status.SUBMITTED:
            return Response(
                {"detail": "Résultats disponibles après soumission."}, status=409
            )
        from pedagogy.mock_exam import UNFINISHED, in_unfinished_run
        if in_unfinished_run(attempt=attempt):
            return Response({"detail": UNFINISHED}, status=409)
        answers = {a.question_id: a for a in attempt.answers.select_related("choice")}
        payload = result_payload(attempt)
        payload["details"] = [
            {
                "question_id": str(q.pk),
                "selected_choice_id": str(answers[q.pk].choice_id)
                if q.pk in answers
                else None,
                "correct_choice_id": str(
                    next(c.pk for c in q.choices.all() if c.is_correct)
                ),
                "explanation": q.explanation,
                "points": q.points,
                "statement": q.statement,
                "reading_passage": q.reading_passage,
                "image_available": bool(q.image_key),
                "image_text": q.image_text,
                "choices": [{"id": str(c.pk), "position": c.position, "label": c.label} for c in q.choices.all()],
                "selected_label": answers[q.pk].choice.label
                if q.pk in answers
                else None,
                "correct_label": next(c.label for c in q.choices.all() if c.is_correct),
                "transcript": self.transcript(q),
            }
            for q in attempt.exam.questions.prefetch_related("choices")
        ]
        return Response(payload)

    def transcript(self, question):
        if question.exam.skill != "listening":
            return ""
        from pedagogy.services import audio_asset
        from rest_framework.exceptions import APIException
        try:
            return audio_asset(question).transcript
        except APIException:
            return "Document historique sans transcription intégrée."


class MyAttemptsView(generics.ListAPIView):
    permission_classes = [IsAuthenticated]
    serializer_class = AttemptSerializer
    pagination_class = CataloguePagination

    @extend_schema(parameters=[OpenApiParameter("latest", bool, description="Seulement la dernière séance terminée de chaque série.")])
    def get(self, request, *args, **kwargs):
        return super().get(request, *args, **kwargs)

    def get_queryset(self):
        expire_overdue(self.request.user)
        attempts = Attempt.objects.filter(user=self.request.user).select_related("exam")
        if self.request.query_params.get("latest") == "1":
            # Catalogue : la dernière séance terminée de chaque série, pour « Reprendre » et « Ma dernière correction ».
            done = attempts.filter(status=Attempt.Status.SUBMITTED)
            last = done.filter(exam=OuterRef("exam")).order_by("-submitted_at").values("pk")[:1]
            attempts = done.filter(pk=Subquery(last))
        return attempts.order_by("-started_at")
