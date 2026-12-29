package domain

import (
	"crypto/rand"
	"sync"
	"time"

	"github.com/oklog/ulid/v2"
)

const (
	PrefixAdmin   = "adm_"
	PrefixToken   = "tok_"
	PrefixWork    = "wrk_"
	PrefixEpisode = "ep_"
	PrefixBinding = "bnd_"
	PrefixFootpr  = "fp_"
	PrefixJob     = "job_"
)

var (
	ulidMu      sync.Mutex
	ulidEntropy = ulid.Monotonic(rand.Reader, 0)
)

// NewID generates a monotonic, lexicographically sortable ULID with the given type prefix.
func NewID(prefix string) string {
	ulidMu.Lock()
	id := ulid.MustNew(ulid.Timestamp(time.Now().UTC()), ulidEntropy)
	ulidMu.Unlock()
	return prefix + id.String()
}
