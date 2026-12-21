package client

import (
	"bytes"
	"context"
	"fmt"
	"io"
	"mime/multipart"
	"net/http"
	"net/url"
	"strings"
	"time"
)

type authContextKey struct{}

// WithAuthorization attaches an Authorization header value to ctx for outbound RAG calls.
func WithAuthorization(ctx context.Context, authHeader string) context.Context {
	if strings.TrimSpace(authHeader) == "" {
		return ctx
	}
	return context.WithValue(ctx, authContextKey{}, authHeader)
}

func applyAuthHeader(ctx context.Context, req *http.Request) {
	if auth, ok := ctx.Value(authContextKey{}).(string); ok && auth != "" {
		req.Header.Set("Authorization", auth)
	}
}

type RAGClient struct {
	BaseURL    string
	HTTPClient *http.Client
}

func New(baseURL string) *RAGClient {
	return &RAGClient{
		BaseURL: baseURL,
		HTTPClient: &http.Client{
			Timeout: 120 * time.Second,
		},
	}
}

func (c *RAGClient) Health() ([]byte, error) {
	resp, err := c.HTTPClient.Get(c.BaseURL + "/healthz")
	if err != nil {
		return nil, err
	}
	defer resp.Body.Close()

	body, err := io.ReadAll(resp.Body)
	if err != nil {
		return nil, err
	}
	if resp.StatusCode < 200 || resp.StatusCode >= 300 {
		return body, fmt.Errorf("rag health check returned status %d", resp.StatusCode)
	}
	return body, nil
}

func (c *RAGClient) Upload(ctx context.Context, filename string, file io.Reader) (int, []byte, error) {
	var buf bytes.Buffer
	mw := multipart.NewWriter(&buf)

	part, err := mw.CreateFormFile("file", filename)
	if err != nil {
		return 0, nil, fmt.Errorf("create form file: %w", err)
	}
	if _, err := io.Copy(part, file); err != nil {
		return 0, nil, fmt.Errorf("copy file: %w", err)
	}
	if err := mw.Close(); err != nil {
		return 0, nil, fmt.Errorf("close multipart writer: %w", err)
	}

	req, err := http.NewRequestWithContext(ctx, http.MethodPost, c.BaseURL+"/upload", &buf)
	if err != nil {
		return 0, nil, err
	}
	req.Header.Set("Content-Type", mw.FormDataContentType())
	applyAuthHeader(ctx, req)

	resp, err := c.HTTPClient.Do(req)
	if err != nil {
		return 0, nil, err
	}
	defer resp.Body.Close()

	body, err := io.ReadAll(resp.Body)
	return resp.StatusCode, body, err
}

func (c *RAGClient) Register(ctx context.Context, payload []byte) (int, []byte, error) {
	return c.postJSON(ctx, "/auth/register", payload)
}

func (c *RAGClient) Login(ctx context.Context, payload []byte) (int, []byte, error) {
	return c.postJSON(ctx, "/auth/login", payload)
}

func (c *RAGClient) Me(ctx context.Context) (int, []byte, error) {
	return c.getJSON(ctx, "/auth/me")
}

func (c *RAGClient) Search(ctx context.Context, payload []byte) (int, []byte, error) {
	return c.postJSON(ctx, "/search", payload)
}

func (c *RAGClient) Ask(ctx context.Context, payload []byte) (int, []byte, error) {
	return c.postJSON(ctx, "/ask", payload)
}

func (c *RAGClient) postJSON(ctx context.Context, path string, payload []byte) (int, []byte, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, c.BaseURL+path, bytes.NewReader(payload))
	if err != nil {
		return 0, nil, err
	}
	req.Header.Set("Content-Type", "application/json")
	applyAuthHeader(ctx, req)

	resp, err := c.HTTPClient.Do(req)
	if err != nil {
		return 0, nil, err
	}
	defer resp.Body.Close()

	body, err := io.ReadAll(resp.Body)
	return resp.StatusCode, body, err
}

func (c *RAGClient) getJSON(ctx context.Context, path string) (int, []byte, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, c.BaseURL+path, nil)
	if err != nil {
		return 0, nil, err
	}
	req.Header.Set("Accept", "application/json")
	applyAuthHeader(ctx, req)

	resp, err := c.HTTPClient.Do(req)
	if err != nil {
		return 0, nil, err
	}
	defer resp.Body.Close()

	body, err := io.ReadAll(resp.Body)
	return resp.StatusCode, body, err
}

func (c *RAGClient) ListDocuments(ctx context.Context) (int, []byte, error) {
	return c.getJSON(ctx, "/documents")
}

func (c *RAGClient) DeleteDocument(ctx context.Context, id string) (int, []byte, error) {
	req, err := http.NewRequestWithContext(ctx, http.MethodDelete, c.BaseURL+"/documents/"+url.PathEscape(id), nil)
	if err != nil {
		return 0, nil, err
	}
	applyAuthHeader(ctx, req)

	resp, err := c.HTTPClient.Do(req)
	if err != nil {
		return 0, nil, err
	}
	defer resp.Body.Close()

	body, err := io.ReadAll(resp.Body)
	return resp.StatusCode, body, err
}
