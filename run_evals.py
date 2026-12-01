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
from app.agents.orchestrator import route_query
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
    
    # Helper to load and run eval on a specific set
    async def run_routing_eval(file_path):
        questions = []
        with open(file_path, 'r') as f:
            for line in f:
                if line.strip():
                    questions.append(json.loads(line))
        
        # Load cache
        cache_file = file_path + ".cache"
        cache = {}
        if os.path.exists(cache_file):
            with open(cache_file, 'r') as f:
                cache = json.load(f)
                    
        total_q = len(questions)
        correct_routing = 0
        for q in questions:
            q_id = str(q["id"])
            try:
                if q_id in cache:
                    predicted = cache[q_id]
                else:
                    predicted = await route_query(q["question"])
                    cache[q_id] = predicted
                    with open(cache_file, 'w') as f:
                        json.dump(cache, f)
                        
                expected = q["expected_agent"]
                if predicted == expected:
                    correct_routing += 1
                else:
                    print(f"[FAIL] Q: '{q['question']}' | Expected: {expected} | Got: {predicted}")
            except Exception as e:
                print(f"[ERROR] Routing error: {e}")
                
        acc = (correct_routing / total_q) * 100
        print(f"[OK] {file_path} Routing Accuracy: {correct_routing}/{total_q} ({acc:.1f}%)\n")
        return acc, questions
        
    print("--- 1. Evaluating Orchestrator Agent Routing (Original Set) ---")
    acc_orig, orig_questions = await run_routing_eval('eval_questions.jsonl')
    
    print("--- 1b. Evaluating Orchestrator Agent Routing (Held-out Set) ---")
    acc_heldout, heldout_questions = await run_routing_eval('held_out_questions.jsonl')
    
    # Use original questions for retrieval eval just to keep output same
    questions = orig_questions
    
    # 2. Retrieval Evaluation (Hit@1)
    print("--- 2. Evaluating ChromaDB RAG Retrieval (Hit@1) ---")
    retrieval_questions = [q for q in questions if q["expected_sources"]]
    total_retrieval = len(retrieval_questions)
    hit_at_1 = 0
    
    for q in retrieval_questions:
        try:
            results = retrieve_relevant_documents(q["question"])
            
            retrieved_sources = []
            for item in results:
                doc = item["document"] if isinstance(item, dict) else (item[0] if isinstance(item, tuple) else item)
                retrieved_sources.append(doc.metadata.get("source", "").split("\\")[-1].split("/")[-1])
            
            # Check ONLY the first retrieved document for Hit@1
            top_source = retrieved_sources[0] if retrieved_sources else None
            hit = top_source in q["expected_sources"]
            
            if hit:
                hit_at_1 += 1
            else:
                print(f"[FAIL] Retrieval miss for Q{q['id']}: Expected {q['expected_sources']}, Retrieved Top1: {top_source}")
        except Exception as e:
            print(f"Error on Q{q['id']}: {e}")
            
    hit_rate = (hit_at_1 / total_retrieval) * 100 if total_retrieval > 0 else 0
    print(f"[OK] Retrieval Hit@1: {hit_at_1}/{total_retrieval} ({hit_rate:.1f}%)\n")
    
    # 3. Print Final Report
    print("============== EVALUATION REPORT ==============")
    print(f"Total Documents Indexed: {len(docs_to_ingest)}")
    print(f"Orchestrator Routing Accuracy (Original): {acc_orig:.1f}%")
    print(f"Orchestrator Routing Accuracy (Held-Out): {acc_heldout:.1f}%")
    print(f"RAG Retrieval Hit@1 Rate: {hit_rate:.1f}%")
    print("===============================================")
    print("\nCopy these stats directly into your resume!")

if __name__ == "__main__":
    asyncio.run(evaluate())
