FINOVA DEPLOYMENT - UPDATED SOURCE

1. Keep a backup of your existing finova folder.
2. Extract this ZIP into your existing finova project folder, replacing matching files.
3. In VS Code terminal, run:
   & "C:\Program Files\Git\cmd\git.exe" add .
   & "C:\Program Files\Git\cmd\git.exe" commit -m "Support Supabase PostgreSQL and fix requirements encoding"
   & "C:\Program Files\Git\cmd\git.exe" push
4. In Render Web Service -> Environment, add DATABASE_URL with your complete
   Supabase Session Pooler PostgreSQL connection string. Replace the password
   placeholder with your actual Supabase database password. Do not share it.
   URL-encode special characters in the password.
5. Confirm Render environment has SECRET_KEY (random secret) and GROQ_API_KEY.
6. Deploy on Render (or wait for automatic deployment) and inspect logs.
7. Test new registration, login, income, expense, budgets, and each feature.

IMPORTANT:
- Existing SQLite users and transactions are NOT migrated. The new hosted
  PostgreSQL database starts empty. Your original local database is unchanged.
- SQLite remains available locally if DATABASE_URL is unset.
- To run the laptop monthly email scheduler for online users, set the SAME
  DATABASE_URL in the laptop environment before starting monthly_scheduler.py.
- The app is not verified against a live Supabase connection here.
- Rotate previously exposed Groq/Gmail secrets before going public.
- Do not add .env, *.db, or connection strings to Git.
- This project handles sensitive financial data: security review is required
  before inviting the public to enter real financial information.
