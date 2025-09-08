from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from django.core.files.storage import default_storage
from django.core.files.base import ContentFile
from django.db import transaction
from google import genai
from PyPDF2 import PdfReader
from dotenv import load_dotenv
import os

from docx import Document as DocxDocument
import json
from .models import UploadedFile, Quiz, ChatHistory
load_dotenv()  # loads .env file

def _extract_text_from_pdf(path: str) -> str:
    reader = PdfReader(path)
    texts = []
    for page in reader.pages:
        texts.append(page.extract_text() or "")
    return "\n".join(texts)


def _extract_text_from_docx(path: str) -> str:
    doc = DocxDocument(path)
    return "\n".join([p.text for p in doc.paragraphs])


def _extract_text_from_txt(path: str) -> str:
    with open(path, 'r', encoding='utf-8', errors='ignore') as f:
        return f.read()


class UploadView(APIView):
    @transaction.atomic
    def post(self, request):
        file_obj = request.FILES.get('file')
        if not file_obj:
            return Response({"detail": "No file uploaded"}, status=status.HTTP_400_BAD_REQUEST)

        saved_path = default_storage.save(f"uploads/{file_obj.name}", ContentFile(file_obj.read()))
        full_path = default_storage.path(saved_path)

        content_type = file_obj.content_type or "application/octet-stream"
        original_name = file_obj.name

        ext = original_name.lower().rsplit('.', 1)[-1]
        try:
            if ext == 'pdf':
                text = _extract_text_from_pdf(full_path)
            elif ext in ('docx',):
                text = _extract_text_from_docx(full_path)
            elif ext in ('txt',):
                text = _extract_text_from_txt(full_path)
            else:
                return Response({"detail": "Unsupported file type"}, status=status.HTTP_400_BAD_REQUEST)
        except Exception as e:
            return Response({"detail": f"Failed to extract text: {e}"}, status=status.HTTP_400_BAD_REQUEST)

        uploaded = UploadedFile.objects.create(
            file=file_obj,  # just pass the file directly
            original_name=original_name,
            content_type=content_type,
            extracted_text=text,
        )

        return Response({"id": uploaded.id, "original_name": uploaded.original_name}, status=status.HTTP_201_CREATED)


import os, re, json
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework import status
from google import genai
from .models import UploadedFile, Quiz

def _extract_json_array(text: str):
	try:
		return json.loads(text)
	except Exception:
		pass
	m = re.search(r"```json\s*([\s\S]*?)\s*```", text, re.IGNORECASE)
	if m:
		try:
			return json.loads(m.group(1))
		except Exception:
			pass
	start = text.find('[')
	end = text.rfind(']') + 1
	if start != -1 and end > start:
		try:
			return json.loads(text[start:end])
		except Exception:
			pass
	return None

SAMPLE_QUIZ = [
	{
		"type": "MCQ",
		"question": "What is AI?",
		"options": ["A field", "A fruit", "A car", "A city"],
		"answer": "A field"
	},
	{
		"type": "Descriptive",
		"question": "Define supervised learning.",
		"answer": "Training with labeled input-output pairs."
	},
	{
		"type": "MCQ",
		"question": "Which is an ML task?",
		"options": ["Classification", "Origami", "Cooking", "Driving"],
		"answer": "Classification"
	},
	{
		"type": "Descriptive",
		"question": "What is overfitting?",
		"answer": "Memorizing training data, performing poorly on new data."
	},
	{
		"type": "MCQ",
		"question": "A common evaluation metric?",
		"options": ["Accuracy", "Length", "Speed", "Color"],
		"answer": "Accuracy"
	}
]

class GenerateQuizView(APIView):
	def post(self, request):
		uploaded_file_id = request.data.get('uploaded_file_id')
		if not uploaded_file_id:
			return Response({"detail": "uploaded_file_id is required"}, status=status.HTTP_400_BAD_REQUEST)
		try:
			uploaded = UploadedFile.objects.get(id=uploaded_file_id)
		except UploadedFile.DoesNotExist:
			return Response({"detail": "Uploaded file not found"}, status=status.HTTP_404_NOT_FOUND)

		source_text = (uploaded.extracted_text or "").strip()
		if not source_text:
			return Response({"detail": "No extracted text available for this file"}, status=status.HTTP_400_BAD_REQUEST)

		max_chars = 12000
		if len(source_text) > max_chars:
			source_text = source_text[:max_chars]

		api_key = os.getenv("GOOGLE_API_KEY")
		raw = ""
		try:
			if not api_key:
				raise RuntimeError("GOOGLE_API_KEY not set")
			client = genai.Client(api_key=api_key)
			prompt = f"""
You are a quiz generator. From the given text, generate EXACTLY 5 questions.
Return ONLY a JSON array with NO extra text, NO markdown, NO backticks.

Each item must be one of:
- MCQ:
  {{
    "type": "MCQ",
    "question": "string",
    "options": ["A","B","C","D"],
    "answer": "one of options"
  }}
- Descriptive:
  {{
    "type": "Descriptive",
    "question": "string",
    "answer": "short reference answer"
  }}

Text:
{source_text}
"""
			resp = client.models.generate_content(model="gemini-1.5-flash", contents=prompt)
			raw = resp.text or ""
			quiz_data = _extract_json_array(raw)
			if not isinstance(quiz_data, list):
				raise ValueError("AI did not return valid JSON array")
		except Exception:
			# Use fallback quiz so the app works even if AI fails
			quiz_data = SAMPLE_QUIZ

		quiz = Quiz.objects.create(uploaded_file=uploaded, quiz_json=quiz_data)
		return Response({"quiz_id": quiz.id, "quiz": quiz.quiz_json}, status=status.HTTP_200_OK)


class ChatView(APIView):
    def post(self, request):
        uploaded_file_id = request.data.get('uploaded_file_id')
        question = request.data.get('question')
        if not question:
            return Response({"detail": "Question is required"}, status=status.HTTP_400_BAD_REQUEST)
        try:
            uploaded = UploadedFile.objects.get(id=uploaded_file_id)
        except UploadedFile.DoesNotExist:
            return Response({"detail": "Uploaded file not found"}, status=status.HTTP_404_NOT_FOUND)
        api_key = os.getenv("GOOGLE_API_KEY")
        client = genai.Client(api_key=api_key)
        prompt = f"""
You are a helpful tutor. Answer the user's question using ONLY the following document text. If the answer is not present, say you don't have enough information.

Document text:
{uploaded.extracted_text}

User question:
{question}
"""
        try:
            response = client.models.generate_content(
                model="gemini-1.5-flash",
                contents=prompt
            )
            answer = response.text or ""
        except Exception as e:
            return Response({"detail": f"AI request failed: {e}"}, status=status.HTTP_400_BAD_REQUEST)

        chat = ChatHistory.objects.create(uploaded_file=uploaded, user_message=question, ai_response=answer)
        return Response({"answer": chat.ai_response}, status=status.HTTP_200_OK)

# Create your views here.
