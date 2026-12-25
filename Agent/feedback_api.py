"""Loopback-only training analysis worker, independent of chat state."""
from fastapi import FastAPI, Request, HTTPException
from starlette.middleware.trustedhost import TrustedHostMiddleware
from training_analysis import analyze,select_feedback

app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1","localhost","testserver"])

@app.get("/health")
def health():
    return {"service":"ng-feedback-v1"}

@app.post("/training/feedback")
def feedback(data:dict,request:Request):
    if "origin" in request.headers or len(str(data))>32000:
        raise HTTPException(400)
    return analyze(data,select_feedback)

if __name__=="__main__":
    import uvicorn
    uvicorn.run(app,host="127.0.0.1",port=8018,access_log=False,proxy_headers=False)
