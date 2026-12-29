package crypto_test

import (
	"strings"
	"testing"

	"github.com/ogas1024/anitrace/internal/adapter/crypto"
)

func TestBoxRoundTripAndTamperDetection(t *testing.T) {
	t.Parallel()

	box, err := crypto.NewBox("super-secret-anitrace-key-0123456789")
	if err != nil {
		t.Fatalf("NewBox() error = %v", err)
	}

	plain := "socks5://user:pass@proxy.example.com:1080"
	enc1, err := box.EncryptString(plain)
	if err != nil {
		t.Fatalf("EncryptString() error = %v", err)
	}
	enc2, err := box.EncryptString(plain)
	if err != nil {
		t.Fatalf("second EncryptString() error = %v", err)
	}
	if enc1 == enc2 {
		t.Fatal("expected random nonces to produce distinct ciphertexts")
	}
	if strings.Contains(enc1, "proxy.example.com") || strings.Contains(enc1, "pass") {
		t.Fatal("ciphertext leaked plaintext")
	}

	got, err := box.DecryptString(enc1)
	if err != nil {
		t.Fatalf("DecryptString() error = %v", err)
	}
	if got != plain {
		t.Fatalf("DecryptString() = %q, want %q", got, plain)
	}

	// Empty string round-trip.
	emptyEnc, err := box.EncryptString("")
	if err != nil || emptyEnc != "" {
		t.Fatalf("EncryptString(\"\") = (%q, %v), want (\"\", nil)", emptyEnc, err)
	}

	// Wrong key must fail decryption.
	otherBox, err := crypto.NewBox("another-secret-anitrace-key-9876543210")
	if err != nil {
		t.Fatalf("NewBox(other) error = %v", err)
	}
	if _, err := otherBox.DecryptString(enc1); err == nil {
		t.Fatal("expected decryption with wrong key to fail")
	}
}

func TestNewBoxRejectsShortKey(t *testing.T) {
	t.Parallel()

	if _, err := crypto.NewBox(""); err == nil {
		t.Fatal("expected empty key to fail")
	}
	if _, err := crypto.NewBox("short-key"); err == nil {
		t.Fatal("expected short key to fail")
	}
}
