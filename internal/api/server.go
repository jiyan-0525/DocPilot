package api

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"time"

	"docpilot/internal/client"
)

const (
	DefaultMaxUploadBytes int64 = 20 << 20 // 20 MB
	maxSearchBodyBytes    int64 = 1 << 20  // 1 MB
	authRateLimit               = 10       // requests per minute per IP
	apiRateLimit                = 60       // requests per minute per IP
)

var pdfMagic = []byte("%PDF-")

type Server struct {
	rag            *client.RAGClient
	mux            *http.ServeMux
	maxUploadBytes int64
	authLimiter    *RateLimiter
	apiLimiter     *RateLimiter
}

func NewServer(rag *client.RAGClient) *Server {
	return NewServerWithMaxUpload(rag, DefaultMaxUploadBytes)
}

func NewServerWithMaxUpload(rag *client.RAGClient, maxUploadBytes int64) *Server {
	if maxUploadBytes <= 0 {
		maxUploadBytes = DefaultMaxUploadBytes
	}
	s := &Server{
		rag:            rag,
		mux:            http.NewServeMux(),
		maxUploadBytes: maxUploadBytes,
		authLimiter:    NewRateLimiter(authRateLimit, time.Minute),
		apiLimiter:     NewRateLimiter(apiRateLimit, time.Minute),
	}
	s.mux.HandleFunc("GET /healthz", s.handleHealthz)
	s.mux.HandleFunc("POST /auth/register", s.authLimiter.Middleware(s.handleRegister))
	s.mux.HandleFunc("POST /auth/login", s.authLimiter.Middleware(s.handleLogin))
	s.mux.HandleFunc("GET /auth/me", s.apiLimiter.Middleware(s.handleMe))
	s.mux.HandleFunc("POST /upload", s.apiLimiter.Middleware(s.handleUpload))
	s.mux.HandleFunc("POST /documents", s.apiLimiter.Middleware(s.handleUpload))
	s.mux.HandleFunc("GET /documents", s.apiLimiter.Middleware(s.handleListDocuments))
	s.mux.HandleFunc("DELETE /documents/{id}", s.apiLimiter.Middleware(s.handleDeleteDocument))
	s.mux.HandleFunc("POST /search", s.apiLimiter.Middleware(s.handleSearch))
	s.mux.HandleFunc("POST /ask", s.apiLimiter.Middleware(s.handleAsk))
	return s
}

func (s *Server) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	s.mux.ServeHTTP(w, r)
}

func (s *Server) handleHealthz(w http.ResponseWriter, _ *http.Request) {
	if _, err := s.rag.Health(); err != nil {
		writeJSON(w, http.StatusBadGateway, map[string]string{
			"status": "degraded",
			"rag":    "unreachable",
		})
		return
	}

	writeJSON(w, http.StatusOK, map[string]string{
		"status": "ok",
		"rag":    "ok",
	})
}

func (s *Server) handleUpload(w http.ResponseWriter, r *http.Request) {
	r.Body = http.MaxBytesReader(w, r.Body, s.maxUploadBytes)

	if err := r.ParseMultipartForm(s.maxUploadBytes); err != nil {
		var maxErr *http.MaxBytesError
		if errors.As(err, &maxErr) {
			writeJSON(w, http.StatusRequestEntityTooLarge, map[string]string{
				"detail": "file exceeds maximum allowed upload size",
			})
			return
		}
		writeJSON(w, http.StatusBadRequest, map[string]string{
			"detail": "invalid multipart form upload",
		})
		return
	}
	if r.MultipartForm != nil {
		defer r.MultipartForm.RemoveAll()
	}

	file, header, err := r.FormFile("file")
	if err != nil {
		writeJSON(w, http.StatusBadRequest, map[string]string{
			"detail": "missing multipart file field 'file'",
		})
		return
	}
	defer file.Close()

	magic := make([]byte, len(pdfMagic))
	n, err := io.ReadFull(file, magic)
	if err != nil && !errors.Is(err, io.EOF) && !errors.Is(err, io.ErrUnexpectedEOF) {
		writeJSON(w, http.StatusBadRequest, map[string]string{
			"detail": "failed to read uploaded file",
		})
		return
	}
	if !bytes.HasPrefix(magic[:n], pdfMagic) {
		writeJSON(w, http.StatusBadRequest, map[string]string{
			"detail": "only valid PDF files are allowed",
		})
		return
	}

	fullReader := io.MultiReader(bytes.NewReader(magic[:n]), file)
	ctx := client.WithAuthorization(r.Context(), r.Header.Get("Authorization"))
	status, body, err := s.rag.Upload(ctx, header.Filename, fullReader)
	if err != nil {
		writeJSON(w, http.StatusBadGateway, map[string]string{
			"detail": "RAG service unreachable",
		})
		return
	}

	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_, _ = w.Write(body)
}

func (s *Server) handleListDocuments(w http.ResponseWriter, r *http.Request) {
	ctx := client.WithAuthorization(r.Context(), r.Header.Get("Authorization"))
	status, body, err := s.rag.ListDocuments(ctx)
	if err != nil {
		writeJSON(w, http.StatusBadGateway, map[string]string{
			"detail": "RAG service unreachable",
		})
		return
	}

	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_, _ = w.Write(body)
}

func (s *Server) handleDeleteDocument(w http.ResponseWriter, r *http.Request) {
	id := r.PathValue("id")
	if id == "" {
		writeJSON(w, http.StatusBadRequest, map[string]string{
			"detail": "missing document id",
		})
		return
	}

	ctx := client.WithAuthorization(r.Context(), r.Header.Get("Authorization"))
	status, body, err := s.rag.DeleteDocument(ctx, id)
	if err != nil {
		writeJSON(w, http.StatusBadGateway, map[string]string{
			"detail": "RAG service unreachable",
		})
		return
	}

	if status == http.StatusNoContent {
		w.WriteHeader(http.StatusNoContent)
		return
	}

	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_, _ = w.Write(body)
}

func (s *Server) handleRegister(w http.ResponseWriter, r *http.Request) {
	s.forwardJSON(w, r, s.rag.Register)
}

func (s *Server) handleLogin(w http.ResponseWriter, r *http.Request) {
	s.forwardJSON(w, r, s.rag.Login)
}

func (s *Server) handleMe(w http.ResponseWriter, r *http.Request) {
	ctx := client.WithAuthorization(r.Context(), r.Header.Get("Authorization"))
	status, body, err := s.rag.Me(ctx)
	if err != nil {
		writeJSON(w, http.StatusBadGateway, map[string]string{
			"detail": "RAG service unreachable",
		})
		return
	}

	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_, _ = w.Write(body)
}

func (s *Server) handleSearch(w http.ResponseWriter, r *http.Request) {
	s.forwardJSON(w, r, s.rag.Search)
}

func (s *Server) handleAsk(w http.ResponseWriter, r *http.Request) {
	s.forwardJSON(w, r, s.rag.Ask)
}

func (s *Server) forwardJSON(
	w http.ResponseWriter,
	r *http.Request,
	forward func(ctx context.Context, payload []byte) (int, []byte, error),
) {
	r.Body = http.MaxBytesReader(w, r.Body, maxSearchBodyBytes)

	payload, err := io.ReadAll(r.Body)
	if err != nil {
		var maxErr *http.MaxBytesError
		if errors.As(err, &maxErr) {
			writeJSON(w, http.StatusRequestEntityTooLarge, map[string]string{
				"detail": "request body too large",
			})
			return
		}
		writeJSON(w, http.StatusBadRequest, map[string]string{
			"detail": "failed to read request body",
		})
		return
	}
	if len(bytes.TrimSpace(payload)) == 0 {
		writeJSON(w, http.StatusBadRequest, map[string]string{
			"detail": "request body must not be empty",
		})
		return
	}

	ctx := client.WithAuthorization(r.Context(), r.Header.Get("Authorization"))
	status, body, err := forward(ctx, payload)
	if err != nil {
		writeJSON(w, http.StatusBadGateway, map[string]string{
			"detail": "RAG service unreachable",
		})
		return
	}

	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_, _ = w.Write(body)
}

func writeJSON(w http.ResponseWriter, status int, payload any) {
	w.Header().Set("Content-Type", "application/json")
	w.WriteHeader(status)
	_ = json.NewEncoder(w).Encode(payload)
}
