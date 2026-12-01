import uuid
from datetime import datetime
from app.agents.rag_agent import query_with_rag
from app.agents.clinical_agent import clinical_analysis, get_llm
from app.config import settings
from app.models.schemas import ChatResponse
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.messages import SystemMessage, HumanMessage

# In-memory storage for chat history and analytics
chat_history: list[ChatResponse] = []
query_stats: dict = {
    "total_queries": 0,
    "agent_usage": {"rag_agent": 0, "clinical_agent": 0, "orchestrator": 0},
    "total_confidence": 0.0
}

ROUTING_SYSTEM_PROMPT = """You are the MedAssist AI Orchestrator. Your job is to route incoming user queries to the correct specialized agent.

Available Agents:
1. "clinical": Use this agent ONLY when the query requires medical reasoning, analyzing drug interactions, evaluating contraindications, cross-referencing patient history against guidelines, or diagnosing risks. 
2. "rag": Use this agent for direct fact retrieval, summarizing patient files, extracting specific data points (like dosages or dates), or answering basic questions that don't require complex medical judgment.
3. "orchestrator": Use this agent for general chat, off-topic questions, or requests to write non-medical content (like essays or code).

Examples:
- "What is the starting dose of Atorvastatin?" -> rag (Simple fact retrieval)
- "Is Atorvastatin safe for a patient with liver disease?" -> clinical (Requires safety reasoning and contraindication checking)
- "When was John Doe admitted?" -> rag (Simple extraction)
- "Are there any dangerous drug interactions in John Doe's discharge list?" -> clinical (Requires interaction analysis)
- "Write an essay about the history of medicine." -> orchestrator (Off-topic/general task)

Return ONLY the exact name of the agent ("clinical", "rag", or "orchestrator"). Do not include any other text.
"""

def get_router_llm():
    # Read from settings, not os.getenv: pydantic-settings loads backend/.env
    # into `settings` but does not export it to os.environ, so os.getenv would
    # miss these values when the server runs under uvicorn.
    provider = settings.ROUTER_PROVIDER
    model = settings.ROUTER_MODEL
    if provider == "ollama":
        from langchain_ollama import ChatOllama
        return ChatOllama(model=model, temperature=0.0)
    elif provider == "groq":
        from langchain_groq import ChatGroq
        return ChatGroq(model=model, api_key=settings.GROQ_API_KEY, temperature=0.0)
    else:
        # Fallback to main LLM
        return get_llm()

async def route_query(query: str) -> str:
    """Uses LLM to route the query to the correct agent."""
    prompt = ChatPromptTemplate.from_messages([
        SystemMessage(content=ROUTING_SYSTEM_PROMPT),
        HumanMessage(content=f"Route this query:\n\n{query}")
    ])
    
    llm = get_router_llm()
    messages = prompt.format_messages()
    response = await llm.ainvoke(messages)
    
    agent = response.content.strip().lower()
    if "clinical" in agent: return "clinical"
    if "rag" in agent: return "rag"
    return "orchestrator"

async def process_query(query: str, conversation_id: str = None) -> ChatResponse:
    """Main orchestrator: routes queries to the appropriate agent."""
    query_stats["total_queries"] += 1
    
    # Use LLM to route
    route = await route_query(query)
    
    if route == "clinical":
        agent_name = "clinical_agent"
        result = await clinical_analysis(query)
    elif route == "rag":
        agent_name = "rag_agent"
        result = await query_with_rag(query)
    else:
        # Fallback to simple orchestrator response
        agent_name = "orchestrator"
        result = {
            "response": "I am a medical assistant. I can only answer clinical questions or summarize patient files.",
            "sources": [],
            "confidence": 1.0,
            "reasoning_steps": ["Routed to orchestrator for general conversation"]
        }
    
    query_stats["agent_usage"][agent_name] += 1
    query_stats["total_confidence"] += result["confidence"]
    
    # Build response
    response = ChatResponse(
        id=str(uuid.uuid4()),
        query=query,
        response=result["response"],
        sources=result["sources"],
        confidence=result["confidence"],
        agent_used=agent_name,
        timestamp=datetime.utcnow(),
        reasoning_steps=result["reasoning_steps"]
    )
    
    chat_history.append(response)
    
    return response


def get_chat_history(limit: int = 50) -> list[ChatResponse]:
    """Get recent chat history."""
    return chat_history[-limit:]


def get_stats() -> dict:
    """Get query statistics."""
    avg_confidence = (
        query_stats["total_confidence"] / query_stats["total_queries"]
        if query_stats["total_queries"] > 0 else 0.0
    )
    return {
        "total_queries": query_stats["total_queries"],
        "agent_usage": query_stats["agent_usage"],
        "avg_confidence": round(avg_confidence, 3)
    }
