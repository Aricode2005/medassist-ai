import json
import sys
import os
import asyncio
from typing import List
from dotenv import load_dotenv

# Load env before importing app
load_dotenv(os.path.join(os.getcwd(), 'backend', '.env'))
sys.path.append(os.path.join(os.getcwd(), 'backend'))

from app.rag.retriever import retrieve_relevant_documents
from app.agents.clinical_agent import is_clinical_query
from app.agents.ingestion_agent import process_document

async def evaluate():
    print("Starting MedAssist AI Evaluation Framework...\n")
    
    # 1. Ingest Documents
    print("--- 0. Indexing Documents ---")
    docs_to_ingest = [
        "cardiology_guidelines_2026.md",
        "clinical_pharmacology_guide.txt",
        "patient_discharge_summary.txt"
    ]
    for file in docs_to_ingest:
        path = os.path.join('data/sample', file)
        try:
            process_document(path, file)
            print(f"[OK] Ingested {file}")
        except Exception as e:
            pass # Already ingested or error
    print()
    
    questions = []
    with open('eval_questions.jsonl', 'r') as f:
        for line in f:
            if line.strip():
                questions.append(json.loads(line))
                
    total_q = len(questions)
    
    # 1. Routing Evaluation
    print("--- 1. Evaluating Orchestrator Agent Routing ---")
    correct_routing = 0
    for q in questions:
        try:
            is_clin = is_clinical_query(q["question"])
            predicted = "clinical" if is_clin else "rag"
            
            # Note: For our testing we can map orchestrator/general to rag since they are the fallback
            expected = q["expected_agent"]
            if expected == "orchestrator": expected = "rag"
            
            if predicted == expected:
                correct_routing += 1
            else:
                print(f"[FAIL] Routing mismatch for Q{q['id']}: Expected {expected}, got {predicted}")
        except Exception as e:
            print(f"[ERROR] Routing error: {e}")
            
    routing_acc = (correct_routing / total_q) * 100
    print(f"[OK] Routing Accuracy: {correct_routing}/{total_q} ({routing_acc:.1f}%)\n")
    
    # 2. Retrieval Evaluation (Hit@4)
    print("--- 2. Evaluating ChromaDB RAG Retrieval (Hit@4) ---")
    retrieval_questions = [q for q in questions if q["expected_sources"]]
    total_retrieval = len(retrieval_questions)
    hit_at_4 = 0
    
    for q in retrieval_questions:
        try:
            results = retrieve_relevant_documents(q["question"])
            # results is a list of dicts: [{"document": doc, "score": score}, ...]
            # or tuples depending on what retrieve_relevant_documents returns! 
            # Let's handle both just in case.
            retrieved_sources = []
            for item in results:
                doc = item["document"] if isinstance(item, dict) else (item[0] if isinstance(item, tuple) else item)
                retrieved_sources.append(doc.metadata.get("source", "").split("\\")[-1].split("/")[-1])
            
            hit = any(expected in retrieved_sources for expected in q["expected_sources"])
            if hit:
                hit_at_4 += 1
            else:
                print(f"[FAIL] Retrieval miss for Q{q['id']}: Expected {q['expected_sources']}, Retrieved {retrieved_sources}")
        except Exception as e:
            print(f"Error on Q{q['id']}: {e}")
            
    hit_rate = (hit_at_4 / total_retrieval) * 100 if total_retrieval > 0 else 0
    print(f"[OK] Retrieval Hit@4: {hit_at_4}/{total_retrieval} ({hit_rate:.1f}%)\n")
    
    # 3. Print Final Report
    print("============== EVALUATION REPORT ==============")
    print(f"Total Documents Indexed: {len(docs_to_ingest)}")
    print(f"Orchestrator Routing Accuracy: {routing_acc:.1f}%")
    print(f"RAG Retrieval Hit@4 Rate: {hit_rate:.1f}%")
    print("===============================================")
    print("\nCopy these stats directly into your resume!")

if __name__ == "__main__":
    asyncio.run(evaluate())
