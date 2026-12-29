package webdist

import (
	"embed"
	"io/fs"
)

//go:embed all:dist
var embedded embed.FS

// FS returns the embedded web production bundle rooted at dist/.
func FS() (fs.FS, error) {
	return fs.Sub(embedded, "dist")
}
