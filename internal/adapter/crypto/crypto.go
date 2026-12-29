package crypto

import (
	"crypto/aes"
	"crypto/cipher"
	"crypto/rand"
	"crypto/sha256"
	"encoding/base64"
	"errors"
	"fmt"
	"io"
	"strings"

	"golang.org/x/crypto/hkdf"

	"github.com/ogas1024/anitrace/internal/domain"
)

const (
	cipherVersionPrefix = "v1:"
	hkdfSalt            = "anitrace-secret-key-v1"
	hkdfInfo            = "anitrace-aes-256-gcm-credentials"
)

// Box encrypts and decrypts sensitive strings with AES-256-GCM using a key derived
// from ANITRACE_SECRET_KEY.
type Box struct {
	aead cipher.AEAD
}

// NewBox derives a 32-byte AES-256 key from secretKey via HKDF-SHA256.
func NewBox(secretKey string) (*Box, error) {
	trimmed := strings.TrimSpace(secretKey)
	if trimmed == "" {
		return nil, domain.ErrSecretKeyMissing
	}
	if len(trimmed) < 16 {
		return nil, fmt.Errorf("%w: must be at least 16 characters", domain.ErrSecretKeyMissing)
	}

	kdf := hkdf.New(sha256.New, []byte(trimmed), []byte(hkdfSalt), []byte(hkdfInfo))
	key := make([]byte, 32)
	if _, err := io.ReadFull(kdf, key); err != nil {
		return nil, fmt.Errorf("derive encryption key: %w", err)
	}

	block, err := aes.NewCipher(key)
	if err != nil {
		return nil, fmt.Errorf("init aes cipher: %w", err)
	}
	aead, err := cipher.NewGCM(block)
	if err != nil {
		return nil, fmt.Errorf("init gcm: %w", err)
	}
	return &Box{aead: aead}, nil
}

// EncryptString encrypts plaintext into a versioned base64 string.
// Empty plaintext returns empty string without encrypting.
func (b *Box) EncryptString(plaintext string) (string, error) {
	if plaintext == "" {
		return "", nil
	}
	nonce := make([]byte, b.aead.NonceSize())
	if _, err := io.ReadFull(rand.Reader, nonce); err != nil {
		return "", fmt.Errorf("generate nonce: %w", err)
	}
	sealed := b.aead.Seal(nonce, nonce, []byte(plaintext), nil)
	return cipherVersionPrefix + base64.StdEncoding.EncodeToString(sealed), nil
}

// DecryptString decrypts a versioned AES-256-GCM string produced by EncryptString.
// Empty ciphertext returns empty string.
func (b *Box) DecryptString(ciphertext string) (string, error) {
	if ciphertext == "" {
		return "", nil
	}
	if !strings.HasPrefix(ciphertext, cipherVersionPrefix) {
		return "", errors.New("unsupported ciphertext format")
	}
	raw, err := base64.StdEncoding.DecodeString(strings.TrimPrefix(ciphertext, cipherVersionPrefix))
	if err != nil {
		return "", fmt.Errorf("decode ciphertext: %w", err)
	}
	nonceSize := b.aead.NonceSize()
	if len(raw) < nonceSize {
		return "", errors.New("ciphertext too short")
	}
	nonce, body := raw[:nonceSize], raw[nonceSize:]
	plain, err := b.aead.Open(nil, nonce, body, nil)
	if err != nil {
		return "", fmt.Errorf("decrypt ciphertext: %w", err)
	}
	return string(plain), nil
}
