.PHONY: install test eval run docker k8s-up k8s-down
install:  ; pip install -r requirements-dev.txt
test:     ; python -m pytest -q
eval:     ; python -m eval.run_eval
run:      ; uvicorn app.main:app --reload
docker:   ; docker build -t agentic-rag:latest . && docker run --rm -p 8000:8000 agentic-rag:latest
k8s-up:   ; kind create cluster --name rag || true
	docker build -t agentic-rag:latest . && kind load docker-image agentic-rag:latest --name rag
	kubectl apply -k k8s && kubectl -n agentic-rag rollout status deploy/agentic-rag
	@echo "Now run: kubectl -n agentic-rag port-forward svc/agentic-rag 8000:80"
k8s-down: ; kind delete cluster --name rag
