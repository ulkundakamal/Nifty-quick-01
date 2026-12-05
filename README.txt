NIFTY Quick OI - Cloud deployment

Files:
- app.py: dashboard server and SAHI option-chain poller
- requirements.txt: Python packages
- render.yaml: Render service definition

Required Render environment variables:
SAHI_KEY_ID      your SAHI API Key ID
SAHI_SECRET      your SAHI API Secret
SAHI_TOTP_SECRET optional authenticator TOTP seed (not the changing 6-digit code)

IMPORTANT:
1. Never put API credentials in GitHub files.
2. Use Render Environment settings for credentials.
3. If SAHI authentication requires a fresh TOTP, the cloud service needs the TOTP seed to generate codes. A changing 6-digit code cannot be stored permanently.
4. Render free services may sleep when idle and are not suitable for guaranteed continuous 30-second polling.
5. The displayed 2/3/5-minute changes require the service to collect snapshots for those durations after startup.
