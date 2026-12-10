web: flask --app wsgi db upgrade && flask --app wsgi init-db && gunicorn wsgi:app --bind 0.0.0.0:$PORT --workers 2 --threads 4 --timeout 120 --access-logfile - --error-logfile -
