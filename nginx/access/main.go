package main

import (
	"context"
	"log"
	"net"
	"net/http"
	"os"
	"time"

	"github.com/MicahParks/keyfunc/v3"
	"github.com/golang-jwt/jwt/v5"
)

const issuer = "https://e0en.cloudflareaccess.com"
const header = "Cf-Access-Jwt-Assertion"

func authorize(audience string, key jwt.Keyfunc) http.HandlerFunc {
	parser := jwt.NewParser(jwt.WithValidMethods([]string{"RS256"}), jwt.WithIssuer(issuer),
		jwt.WithAudience(audience), jwt.WithExpirationRequired())
	return func(w http.ResponseWriter, r *http.Request) {
		values := r.Header.Values(header)
		if len(values) == 1 && values[0] != "" {
			if _, err := parser.Parse(values[0], key); err == nil {
				w.WriteHeader(http.StatusNoContent)
				return
			}
		}
		w.WriteHeader(http.StatusForbidden)
	}
}

func main() {
	aud := os.Getenv("ACCESS_AUD")
	if aud == "" {
		log.Fatal("missing ACCESS_AUD")
	}
	failOpen := false
	keys, err := keyfunc.NewDefaultOverrideCtx(context.Background(), []string{issuer + "/cdn-cgi/access/certs"}, keyfunc.Override{
		NoErrorReturnFirstHTTPReq: &failOpen, HTTPTimeout: 5 * time.Second, RefreshInterval: time.Hour,
	})
	if err != nil {
		log.Fatal(err)
	}
	socket := os.Getenv("RUNTIME_DIRECTORY") + "/auth.sock"
	listener, err := net.Listen("unix", socket)
	if err != nil {
		log.Fatal(err)
	}
	// nginx workers run under a separate user. Only the service can replace the socket.
	if err := os.Chmod(socket, 0666); err != nil {
		log.Fatal(err)
	}
	server := http.Server{Handler: authorize(aud, keys.Keyfunc), ReadHeaderTimeout: 5 * time.Second, MaxHeaderBytes: 16384}
	log.Fatal(server.Serve(listener))
}
