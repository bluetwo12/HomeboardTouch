FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 HOMEBOARD_DATA_DIR=/data TZ=America/New_York
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends tzdata ffmpeg && rm -rf /var/lib/apt/lists/*
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY server.py homeboard_features.py household_auth.py household_settings.py photo_upload.py google_calendar.py recipes.py recipe_video.py recipe_links.py meal_planning.py family.py walmart_search.py local_assistant.py astronomy_data.py weather_data.py fun_holidays.py voice_audio.py config.example.json ./
COPY static ./static
RUN mkdir /data && chown 1000:1000 /data
USER 1000:1000
EXPOSE 8080
CMD ["python", "server.py"]
