package main

import (
	"os"
	"strings"
	"sync"
	"syscall"
	"time"
)

// One "uci show <package>" per config change instead of one "uci get" process per key.
// A snapshot is valid while both the committed file and the pending-delta file are unchanged.

type uciFileStamp struct {
	ino   uint64
	size  int64
	mtime int64
	ctime int64
}

type uciPkgSnapshot struct {
	conf, delta uciFileStamp
	raw         string
	vals        map[string]string
}

var (
	uciConfDir     = "/etc/config/"
	uciDeltaDir    = "/tmp/.uci/"
	uciShowPkgFn   = uciShowPkgExec
	uciCacheMu     sync.Mutex
	uciCacheByPkg  = map[string]*uciPkgSnapshot{}
	uciCacheSettle = int64(2 * time.Second)
)

func uciShowPkgExec(pkg string) (string, error) {
	out, err := outputCmdTimeout(5*time.Second, "uci", "-q", "show", pkg)
	return string(out), err
}

func stampUciFile(path string) uciFileStamp {
	fi, err := os.Stat(path)
	if err != nil {
		return uciFileStamp{}
	}
	s := uciFileStamp{size: fi.Size(), mtime: fi.ModTime().UnixNano()}
	if st, ok := fi.Sys().(*syscall.Stat_t); ok {
		s.ino = uint64(st.Ino)
		s.ctime = int64(st.Ctim.Sec)*int64(time.Second) + int64(st.Ctim.Nsec)
	}
	return s
}

// Coarse file timestamps can hide a second write right after the first one, so a file
// changed within the last moments is read but not kept.
func (s uciFileStamp) settled(now int64) bool {
	d := now - s.ctime
	return s.ctime == 0 || d > uciCacheSettle || d < -uciCacheSettle
}

func uciSnapshot(pkg string) *uciPkgSnapshot {
	if pkg == "" || strings.ContainsAny(pkg, "/ \t\r\n") {
		return nil
	}
	uciCacheMu.Lock()
	defer uciCacheMu.Unlock()
	conf, delta := stampUciFile(uciConfDir+pkg), stampUciFile(uciDeltaDir+pkg)
	if c := uciCacheByPkg[pkg]; c != nil && c.conf == conf && c.delta == delta {
		return c
	}
	delete(uciCacheByPkg, pkg)
	if conf == (uciFileStamp{}) {
		return nil
	}
	raw, err := uciShowPkgFn(pkg)
	if err != nil {
		return nil
	}
	c := &uciPkgSnapshot{conf: conf, delta: delta, raw: raw, vals: parseUciShow(raw)}
	now := time.Now().UnixNano()
	if conf.settled(now) && delta.settled(now) {
		uciCacheByPkg[pkg] = c
	}
	return c
}

func uciGetCached(key string) string {
	pkg, rest, ok := strings.Cut(key, ".")
	// Hidden names (cfgXXXXXX) and negative indexes are not in "uci show" output.
	if !ok || strings.HasPrefix(rest, "cfg") || strings.Contains(rest, "[-") {
		return uciGetExec(key)
	}
	c := uciSnapshot(pkg)
	if c == nil {
		return uciGetExec(key)
	}
	return c.vals[key]
}

func uciShowWirelessCached() (string, error) {
	if c := uciSnapshot("wireless"); c != nil {
		return c.raw, nil
	}
	return uciShowWirelessExec()
}

// parseUciShow reads key=value lines as "uci get" would print them. Values are
// single-quoted, may span lines, and lists are several quoted items.
func parseUciShow(raw string) map[string]string {
	vals := make(map[string]string)
	for i := 0; i < len(raw); {
		eq := strings.IndexByte(raw[i:], '=')
		if eq < 0 {
			break
		}
		key := raw[i : i+eq]
		i += eq + 1
		var items []string
		for i < len(raw) && raw[i] != '\n' {
			if raw[i] == ' ' {
				i++
				continue
			}
			var b strings.Builder
			quoted := false
			for i < len(raw) {
				ch := raw[i]
				if ch == '\'' {
					quoted = !quoted
				} else if !quoted && ch == '\\' && i+1 < len(raw) {
					i++
					b.WriteByte(raw[i])
				} else if !quoted && (ch == ' ' || ch == '\n') {
					break
				} else {
					b.WriteByte(ch)
				}
				i++
			}
			items = append(items, b.String())
		}
		i++
		if len(items) > 1 {
			for n, it := range items {
				if strings.ContainsAny(it, " \t\r\n") {
					items[n] = "'" + strings.ReplaceAll(it, "'", `'\''`) + "'"
				}
			}
		}
		vals[key] = strings.TrimSpace(strings.Join(items, " "))
	}
	return vals
}
