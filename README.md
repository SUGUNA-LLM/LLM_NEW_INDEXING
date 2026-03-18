# 🧾 Smart-Ingest Service

## 🚀 Short Summary
Smart-Ingest is a tool that helps computers "read" and "remember" large amounts of information from files. It takes documents from the cloud, breaks them into small pieces, and turns them into a special math code that AI can understand. This makes it possible for an AI to quickly find the right information when you ask it a question!

---

## 🎯 Clear Vision
**The Problem:** AI models like ChatGPT have a limit on how much they can read at once. If you have a 1,000-page book, the AI can't "see" all of it in one go.

**The Solution:** This system solves that by acting as a smart librarian. It organizes information into a searchable digital library. When you ask a question, the system finds the exact page and paragraph you need and gives it to the AI. This can be used for company knowledge bases, research assistants, or smart customer support.

---

## 📁 Project Folder Structure
- **app/api/routes** → This is the "front door." It handles requests from users (like "Upload this file").
- **app/core** → The "brain settings." It contains settings and logging so we know what the app is doing.
- **app/db** → The "memory storage." It handles how we talk to the database where information is kept.
- **app/services** → The "worker bees." These files do the heavy lifting like math and text processing.
- **app/utils** → The "toolbox." Contains helpful tools for talking to cloud storage like AWS S3.

---

## 📄 File-by-File Explanation

### 🛠 Core Files
- **run.py**: The "start button." Run this to turn the whole system on.
- **app/main.py**: The "manager." It sets up the app and makes sure the database is ready.
- **app/core/config.py**: The "settings list." It stores passwords and server addresses safely.
- **app/core/logging.py**: The "diary." It writes down everything that happens so we can fix bugs.

### 💾 Database Files
- **app/db/database.py**: The "bridge" that connects our app to the PostgreSQL database.
- **app/db/models.py**: The "blueprints." It defines what a "chunk" of text looks like in memory.
- **app/db/repository.py**: The "librarian." It handles saving and finding data in the database.

### ⚙️ Service Files (The Workers)
- **chunking_service.py**: The "scissors." It cuts long documents into smaller, bite-sized pieces.
- **embedding_service.py**: The "translator." It turns human words into long lists of numbers (vectors) that AI understands.
- **indexing_service.py**: The "orchestra conductor." it manages the whole process from downloading a file to saving it.
- **validation_service.py**: The "inspector." It checks every row of data to make sure it isn't broken or empty.

---

## ⚡ Quick Start

### 1. Requirements
- **Python 3.10 or higher** installed on your computer.

### 2. Create a Virtual Environment
Think of this as a "clean room" for just this project.
```powershell
python -m venv venv
```

### 3. Activate the Environment
**Windows:**
```powershell
.\venv\Scripts\activate
```
**Linux/Mac:**
```bash
source venv/bin/activate
```

### 4. Install the Dependencies
Download all the tools the app needs.
```bash
pip install -r requirements.txt
```

### 5. Run the Application
```powershell
python run.py
```

---

## 🌐 How to Open in Browser
Once the app is running, open your web browser and go to:
**[http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)**

This opens the **Swagger UI**. It's a magic page where you can see all the "buttons" (endpoints) of our app and try them out without writing any code!

---

## 🔌 API Endpoints

### 📤 Upload Local CSV
- **Endpoint:** `/api/ingestion/upload/csv/manual`
- **Method:** `POST`
- **Purpose**: Upload a CSV file from your own computer.
- **Request**: A `.csv` file with columns like `domain`, `sub_domain`, and `clean_text`.
- **Response**: A message saying "Success" and how many rows were saved.

**CURL Example:**
```bash
curl -X 'POST' \
  'http://127.0.0.1:8000/api/ingestion/upload/csv/manual' \
  -H 'accept: application/json' \
  -H 'Content-Type: multipart/form-data' \
  -F 'file=@my_data.csv'
```

### ☁️ Sync from S3
- **Endpoint:** `/api/ingestion/upload/csv`
- **Method:** `POST`
- **Purpose**: Automatically grab files from your AWS S3 cloud storage.
- **Response**: List of files processed from the cloud.

---

## ⚙️ Configuration
The app uses a file named `.env` to store secrets. You need to set:
- `DATABASE_URL`: Where your Postgres database is.
- `AWS_ACCESS_KEY_ID`: Your cloud password.
- `S3_BUCKET_NAME`: The name of your cloud storage folder.

---

## ▶️ Running the Application
When you start the server:
1. It connects to **PostgreSQL**.
2. It makes sure the **pgvector** extra is turned on (this is for math).
3. It creates the tables (shelves) to store your data.
4. It waits for you to upload a file!

---

## ✨ Features
- ✅ **Fast Processing:** Handles thousands of lines in seconds.
- ✅ **Smart Chunking:** Doesn't cut sentences in half; it keeps context. 
- ✅ **AI Vectors:** Uses `all-MiniLM-L6-v2` for high-quality search.
- ✅ **Cloud Ready:** Works perfectly with Amazon S3.
- ✅ **Safe:** Validates data so it doesn't crash on bad files.

---

## 🔄 Processing Flow
1. **Input**: You upload a CSV file or trigger an S3 sync.
2. **Check**: The **Inspector** (Validation) ensures the data is good.
3. **Cut**: The **Scissors** (Chunking) split text into overlapping pieces.
4. **Math**: The **Translator** (Embedding) turns text into 384 numbers.
5. **Save**: The **Librarian** (Repository) saves it all into the database.

---

## ⚠️ Error Handling & Logging
If something goes wrong (like a bad password), the app won't just "quit." It writes a message in the console in a clear format (JSON) so you can see exactly what happened and fix it.

---

## 🚀 Production Notes
- **Scaling:** You can run many copies of this app at once to handle millions of files.
- **Database:** Use a hosted database like AWS RDS for better reliability.
- **Security:** Always keep your `.env` file secret! Never share it.
