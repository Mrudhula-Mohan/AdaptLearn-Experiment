## Deployment and Experiment Summary

The AdaptLearn-Experiment application was deployed using Render with a PostgreSQL production database.

### Production Deployment
- Hosting platform: Render
- Application framework: Flask
- Production server: Gunicorn
- Database: PostgreSQL
- Deployment branch: main

### Experiment Participation and Data Collection
- 76 participants registered on the application.
- Participants were allocated equally between LinUCB and Linear Thompson Sampling, with 38 participants assigned to each algorithm.
- 75 participants had at least one recorded learning-session submission.
- 69 participants completed all four learning sessions.
- 68 final assessment submissions were recorded.
- A total of 286 learning-session records were stored.

### Testing and Data Management
- Tested participant registration and quiz submissions.
- Verified storage of learning-session and final assessment results.
- Verified the presence of both algorithm model states.
- Exported PostgreSQL database tables into CSV files for research-data analysis.
- Maintained a separate database backup.

Participant-level research data and database backups are maintained separately and are not included in this repository.