package judge

import (
	"time"
	"crypto/sha256"
	"encoding/hex"
	"os"
)

type options struct {
	// scheme://host:port .
	EndpointURL string
	Token       string
	sha256Token string
	// 请求超时时间
	// 如果 Timeout 为 0，那么意味着不会超时
	Timeout time.Duration
}

// DefaultOptions 的 Token 来自环境变量 TOKEN
var DefaultOptions = &options{
	EndpointURL: "http://127.0.0.1:12358",
	Token:       os.Getenv("TOKEN"),
	sha256Token: hashToken(os.Getenv("TOKEN")),
	Timeout:     10 * time.Second,
}

func hashToken(token string) string {
	sum := sha256.Sum256([]byte(token))
	return hex.EncodeToString(sum[:])
}

type Option func(*options)

func WithEndpointURL(u string) Option {
	return func(o *options) {
		o.EndpointURL = u
	}
}

func WithToken(token string) Option {
	return func(o *options) {
		o.Token = token
		o.sha256Token = hashToken(token)
	}
}

func WithTimeout(timeout time.Duration) Option {
	return func(o *options) {
		o.Timeout = timeout
	}
}
