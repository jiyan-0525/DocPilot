// package main

// import (
// 	"fmt"
// 	"log"
// 	"net/http"
// )

// func healthz(w http.ResponseWriter, r *http.Request) {
// 	fmt.Fprintln(w, "OK")
// }

// func main() {
// 	http.HandleFunc("/healthz", healthz)
// 	log.Println("Starting server on :8000")
// 	log.Fatal(http.ListenAndServe(":8000", nil))
// }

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
