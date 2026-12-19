package main

import (
	"log"
	"net/http"
	"os"

	"docpilot/internal/api"
	"docpilot/internal/client"
)

func main() {
	port := envOrDefault("PORT", "8080")
	ragURL := envOrDefault("RAG_BASE_URL", "http://localhost:8000")

	rag := client.New(ragURL)
	srv := api.NewServer(rag)

	addr := ":" + port
	log.Printf("DocPilot Go API listening on %s (RAG: %s)", addr, ragURL)
	if err := http.ListenAndServe(addr, srv); err != nil {
		log.Fatal(err)
	}
}

func envOrDefault(key, fallback string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return fallback
}
