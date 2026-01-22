# DEPLOYED.
### New Service URL : https://spikedai-production-application-822359826336.us-central1.run.app/docs

### Service URL (Only for notetaker & Sentiment): https://sales-assistant-service-822359826336.asia-south1.run.app 

### #Recall related endpoints on a different instance, contact Mihir.

--- 
# Production Deployment (Non GPU) 
Run to Update: 


## Docker Build
```
gcloud builds submit --tag us-docker.pkg.dev/spikedai/spikedai-prod/spikedai-production-application_non-gpu
```

## Deploy container on Google Cloud Run
```
gcloud run deploy spikedai-production-application --image us-docker.pkg.dev/spikedai/spikedai-prod/spikedai-production-application_non-gpu --region us-central1 --execution-environment gen2 --allow-unauthenticated --set-secrets OPENAI_API_KEY=OPENAI_API_KEY:latest,GROQ_API_KEY=groq-api-key:1,VEXA_API_KEY=vexa-api-key:latest,SUPABASE_URL=SUPABASE_URL:latest,SUPABASE_KEY=SUPABASE_KEY:latest --update-env-vars GCS_BUCKET_NAME=spikedai-bucket-one --memory 8Gi --cpu 4 --timeout 600s
```


## Local Set up
Install python V 3.11
```
 python -3.11 -m venv testing
```

```
testing/Scripts/activate
```

```
pip install -r requirements.txt
```
Download gcloud SDK
```
gcloud auth login
```
Enable ADC (this replaces JSON keys)
```
gcloud auth application-default login
```

```
uvicorn main:app --reload
```
