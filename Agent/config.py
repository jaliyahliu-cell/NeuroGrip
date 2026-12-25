from dotenv import load_dotenv
from langchain_deepseek import ChatDeepSeek

# load environment variables
load_dotenv()

# initialize the LLM
llm = ChatDeepSeek(
    model = "deepseek-v4-pro",
    temperature = 0.3,
    max_retries = 0
)