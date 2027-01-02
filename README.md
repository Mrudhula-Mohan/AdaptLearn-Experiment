## Deployment and Production Testing

The AdaptLearn-Experiment application was deployed using Render with a PostgreSQL production database.

### Deployment Configuration

- Hosting platform: Render
- Application framework: Flask
- Production server: Gunicorn
- Database: PostgreSQL
- Deployment branch: main
- Gunicorn configured with a single worker to maintain consistency in the in-process model updates.

### Deployment and Testing Activities

- Configured the production PostgreSQL database.
- Connected the Flask application to the production database using environment variables.
- Configured Gunicorn for production deployment.
- Verified application availability through the deployed URL.
- Tested participant registration and assessment submissions.
- Verified storage of participant information, learning session results and final assessment results.
- Exported database tables into CSV files for research-data verification and analysis.
- Verified the presence of LinUCB and Linear Thompson Sampling model records.

### Experiment Participation

- 76 participants registered on the application.
- 38 participants were assigned to LinUCB.
- 38 participants were assigned to Linear Thompson Sampling.
- 75 participants had at least one recorded learning-session submission.
- 69 participants completed all four learning sessions.
- 68 final assessment submissions were recorded.

### Research Data Management

The production database stores participant registrations, session results, final assessment results and algorithm model states.

Database backups and CSV exports are maintained separately and are not committed to this repository to protect participant information.

## Deployment Screenshots

The following screenshots document the production deployment, database configuration, application testing and research-data export process.

### 1. Production Deployment on Render

![Render production deployment](screenshots/render-deployment.png)

### 2. PostgreSQL Database Configuration

![PostgreSQL database configuration](screenshots/database-setup.png)

### 3. Participant Registration Interface

![Participant registration page](screenshots/registration-page.png)

### 4. Learning Session Interface

The screenshot below shows the learning interface, including the session progress indicator, learning roadmap, instructional content and assigned UI variant.

![Learning session interface](screenshots/learning-window.png)

### 5. Assessment Testing

![Assessment testing interface](screenshots/assessment-testing.png)

### 6. Research Data Export

![Research data export](screenshots/data-export.png)