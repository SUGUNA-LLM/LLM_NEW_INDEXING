import uvicorn
import os
from dotenv import load_dotenv

if __name__ == "__main__":
    # Ensure environment variables are loaded if running manually
    load_dotenv()
    
    # Run the application
    # app/main.py:app
    uvicorn.run(
        "app.main:app", 
        host="0.0.0.0", 
        port=8000, 
        reload=True,
        log_level="info"
    )
