package api

import (
	"bytes"
	"io"
	"mime/multipart"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"docpilot/internal/client"
)

func buildUploadRequest(t *testing.T, target, filename string, content []byte) *http.Request {
	t.Helper()
	var buf bytes.Buffer
	mw := multipart.NewWriter(&buf)

	part, err := mw.CreateFormFile("file", filename)
	if err != nil {
		t.Fatalf("create form file: %v", err)
	}
	if _, err := part.Write(content); err != nil {
		t.Fatalf("write content: %v", err)
	}
	if err := mw.Close(); err != nil {
		t.Fatalf("close multipart writer: %v", err)
	}

	req := httptest.NewRequest(http.MethodPost, target, &buf)
	req.Header.Set("Content-Type", mw.FormDataContentType())
	return req
}

func TestHealthzOK(t *testing.T) {
	rag := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/healthz" {
			t.Errorf("unexpected path: %s", r.URL.Path)
		}
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte(`{"status":"ok"}`))
	}))
	defer rag.Close()

	srv := NewServer(client.New(rag.URL))
	rec := httptest.NewRecorder()
	srv.ServeHTTP(rec, httptest.NewRequest(http.MethodGet, "/healthz", nil))

	if rec.Code != http.StatusOK {
		t.Fatalf("expected 200, got %d (%s)", rec.Code, rec.Body.String())
	}
}

func TestUploadValidPDF(t *testing.T) {
	pdfBytes := []byte("%PDF-1.4\nhello docpilot")
	var forwardedBytes []byte
	var forwardedFilename string

	rag := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/upload" {
			t.Errorf("unexpected path: %s", r.URL.Path)
		}
		f, hdr, err := r.FormFile("file")
		if err != nil {
			t.Fatalf("rag form file: %v", err)
		}
		defer f.Close()
		forwardedFilename = hdr.Filename
		forwardedBytes, _ = io.ReadAll(f)

		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte(`{"filename":"sample.pdf","pages":1,"chunks":1,"embedded":true}`))
	}))
	defer rag.Close()

	srv := NewServer(client.New(rag.URL))
	rec := httptest.NewRecorder()
	req := buildUploadRequest(t, "/upload", "sample.pdf", pdfBytes)
	srv.ServeHTTP(rec, req)

	if rec.Code != http.StatusOK {
		t.Fatalf("expected 200, got %d (%s)", rec.Code, rec.Body.String())
	}
	if forwardedFilename != "sample.pdf" {
		t.Errorf("expected filename sample.pdf, got %q", forwardedFilename)
	}
	if !bytes.Equal(forwardedBytes, pdfBytes) {
		t.Errorf("forwarded PDF bytes mismatch: got %q", forwardedBytes)
	}
}

func TestUploadRejectsNonPDF(t *testing.T) {
	ragCalled := false
	rag := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		ragCalled = true
		w.WriteHeader(http.StatusOK)
	}))
	defer rag.Close()

	srv := NewServer(client.New(rag.URL))
	rec := httptest.NewRecorder()
	req := buildUploadRequest(t, "/upload", "fake.pdf", []byte("not a real pdf"))
	srv.ServeHTTP(rec, req)

	if rec.Code != http.StatusBadRequest {
		t.Fatalf("expected 400, got %d (%s)", rec.Code, rec.Body.String())
	}
	if ragCalled {
		t.Fatal("expected RAG service NOT to be called for non-PDF upload")
	}
}

func TestUploadRejectsOversizedFile(t *testing.T) {
	ragCalled := false
	rag := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		ragCalled = true
		w.WriteHeader(http.StatusOK)
	}))
	defer rag.Close()

	srv := NewServerWithMaxUpload(client.New(rag.URL), 256)
	rec := httptest.NewRecorder()
	bigPDF := append([]byte("%PDF-1.4\n"), bytes.Repeat([]byte("a"), 512)...)
	req := buildUploadRequest(t, "/upload", "big.pdf", bigPDF)
	srv.ServeHTTP(rec, req)

	if rec.Code != http.StatusRequestEntityTooLarge {
		t.Fatalf("expected 413, got %d (%s)", rec.Code, rec.Body.String())
	}
	if ragCalled {
		t.Fatal("expected RAG service NOT to be called for oversized upload")
	}
}

func TestSearchForwardsJSON(t *testing.T) {
	var gotBody string
	rag := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/search" {
			t.Errorf("unexpected path: %s", r.URL.Path)
		}
		b, _ := io.ReadAll(r.Body)
		gotBody = string(b)

		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte(`{"query":"test","mode":"vector","results":[]}`))
	}))
	defer rag.Close()

	srv := NewServer(client.New(rag.URL))
	rec := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/search", strings.NewReader(`{"query":"test","mode":"vector"}`))
	req.Header.Set("Content-Type", "application/json")
	srv.ServeHTTP(rec, req)

	if rec.Code != http.StatusOK {
		t.Fatalf("expected 200, got %d (%s)", rec.Code, rec.Body.String())
	}
	if gotBody != `{"query":"test","mode":"vector"}` {
		t.Errorf("unexpected forwarded body: %s", gotBody)
	}
}

func TestAskForwardsJSON(t *testing.T) {
	var gotBody string
	rag := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/ask" {
			t.Errorf("unexpected path: %s", r.URL.Path)
		}
		b, _ := io.ReadAll(r.Body)
		gotBody = string(b)

		w.Header().Set("Content-Type", "application/json")
		w.WriteHeader(http.StatusOK)
		_, _ = w.Write([]byte(`{"question":"hi","answer":"hello [p. 1]","citations":[],"sources":[],"grounded":true,"mode":"vector"}`))
	}))
	defer rag.Close()

	srv := NewServer(client.New(rag.URL))
	rec := httptest.NewRecorder()
	req := httptest.NewRequest(http.MethodPost, "/ask", strings.NewReader(`{"question":"hi","mode":"vector"}`))
	req.Header.Set("Content-Type", "application/json")
	srv.ServeHTTP(rec, req)

	if rec.Code != http.StatusOK {
		t.Fatalf("expected 200, got %d (%s)", rec.Code, rec.Body.String())
	}
	if gotBody != `{"question":"hi","mode":"vector"}` {
		t.Errorf("unexpected forwarded body: %s", gotBody)
	}
}
