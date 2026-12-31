package main

import (
	"crypto/rand"
	"crypto/rsa"
	"net/http/httptest"
	"testing"
	"time"

	"github.com/golang-jwt/jwt/v5"
)

func TestAuthorize(t *testing.T) {
	key, err := rsa.GenerateKey(rand.Reader, 2048)
	if err != nil {
		t.Fatal(err)
	}
	trusted := &key.PublicKey
	handler := authorize("feeder", func(*jwt.Token) (any, error) { return trusted, nil })
	sign := func(key *rsa.PrivateKey, iss, aud string, expiry time.Duration) string {
		claims := jwt.MapClaims{"iss": iss, "aud": []string{aud}}
		if expiry != 0 {
			claims["exp"] = time.Now().Add(expiry).Unix()
		}
		token, err := jwt.NewWithClaims(jwt.SigningMethodRS256, claims).SignedString(key)
		if err != nil {
			t.Fatal(err)
		}
		return token
	}
	valid := sign(key, issuer, "feeder", time.Hour)
	other, err := rsa.GenerateKey(rand.Reader, 2048)
	if err != nil {
		t.Fatal(err)
	}
	wrongSignature := sign(other, issuer, "feeder", time.Hour)
	for _, tc := range []struct {
		name   string
		values []string
		want   int
	}{
		{"valid", []string{valid}, 204},
		{"wrong signature", []string{wrongSignature}, 403},
		{"missing", nil, 403},
		{"duplicate", []string{valid, valid}, 403},
		{"malformed", []string{"invalid"}, 403},
		{"other app", []string{sign(key, issuer, "other", time.Hour)}, 403},
		{"other issuer", []string{sign(key, "other", "feeder", time.Hour)}, 403},
		{"expired", []string{sign(key, issuer, "feeder", -time.Hour)}, 403},
		{"no expiry", []string{sign(key, issuer, "feeder", 0)}, 403},
	} {
		t.Run(tc.name, func(t *testing.T) {
			r := httptest.NewRequest("GET", "/", nil)
			for _, v := range tc.values {
				r.Header.Add(header, v)
			}
			w := httptest.NewRecorder()
			handler(w, r)
			if w.Code != tc.want {
				t.Fatalf("got %d, want %d", w.Code, tc.want)
			}
		})
	}
}
