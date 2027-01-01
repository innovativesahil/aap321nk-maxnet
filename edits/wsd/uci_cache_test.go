package main

import (
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

func setupUciCache(t *testing.T, body string) (string, *int) {
	t.Helper()
	dir := t.TempDir()
	oc, od, of, os_ := uciConfDir, uciDeltaDir, uciShowPkgFn, uciCacheSettle
	uciConfDir, uciDeltaDir = dir+"/c/", dir+"/d/"
	uciCacheSettle = 0
	_ = os.Mkdir(uciConfDir, 0700)
	_ = os.Mkdir(uciDeltaDir, 0700)
	n := 0
	uciShowPkgFn = func(p string) (string, error) { n++; b, err := os.ReadFile(uciConfDir + p); return string(b), err }
	t.Cleanup(func() {
		uciConfDir, uciDeltaDir, uciShowPkgFn, uciCacheSettle = oc, od, of, os_
		uciCacheByPkg = map[string]*uciPkgSnapshot{}
	})
	if err := os.WriteFile(uciConfDir+"x", []byte(body), 0600); err != nil {
		t.Fatal(err)
	}
	time.Sleep(20 * time.Millisecond)
	return dir, &n
}

func TestUciCacheReuseAndInvalidate(t *testing.T) {
	_, n := setupUciCache(t, "x.a=sec\nx.a.k='1'\n")
	for i := 0; i < 50; i++ {
		if uciGetCached("x.a.k") != "1" || uciGetCached("x.a") != "sec" || uciGetCached("x.a.none") != "" {
			t.Fatal("wrong value")
		}
	}
	if *n != 1 {
		t.Fatalf("want 1 read, got %d", *n)
	}
	tmp := uciConfDir + ".new"
	_ = os.WriteFile(tmp, []byte("x.a=sec\nx.a.k='2'\n"), 0600)
	_ = os.Rename(tmp, uciConfDir+"x")
	time.Sleep(20 * time.Millisecond)
	if uciGetCached("x.a.k") != "2" || *n != 2 {
		t.Fatalf("commit not seen, reads %d", *n)
	}
	_ = os.WriteFile(uciDeltaDir+"x", []byte("x.a.k='3'\n"), 0600)
	time.Sleep(20 * time.Millisecond)
	uciGetCached("x.a.k")
	if *n != 3 {
		t.Fatal("pending change not seen")
	}
}

func TestUciCacheDoesNotKeepFreshFiles(t *testing.T) {
	_, n := setupUciCache(t, "x.a=sec\n")
	uciCacheSettle = int64(time.Hour)
	uciGetCached("x.a")
	uciGetCached("x.a")
	if *n != 2 {
		t.Fatalf("fresh file was cached, reads %d", *n)
	}
}

func TestParseUciShow(t *testing.T) {
	v := parseUciShow("p.s=type\np.s.q='it'\\''s'\np.s.l='a' 'b'\np.s.m='one\ntwo=2'\np.@z[0].e=''\np.s.w='x y' 'z'\n")
	for k, want := range map[string]string{"p.s": "type", "p.s.q": "it's", "p.s.l": "a b", "p.s.m": "one\ntwo=2", "p.@z[0].e": "", "p.s.w": "'x y' z"} {
		if got, ok := v[k]; !ok || got != want {
			t.Errorf("%s = %q want %q", k, got, want)
		}
	}
}

// On a real router: every key must equal what "uci get" prints. Prints counts only.
func TestUciParityOnDevice(t *testing.T) {
	if _, err := exec.LookPath("uci"); err != nil {
		t.Skip("no uci")
	}
	files, _ := filepath.Glob("/etc/config/*")
	keys, bad := 0, 0
	for _, f := range files {
		c := uciSnapshot(filepath.Base(f))
		if c == nil {
			continue
		}
		for k, v := range c.vals {
			keys++
			if v != uciGetExec(k) {
				bad++
				t.Errorf("mismatch: %s", strings.SplitN(k, "=", 2)[0])
			}
		}
	}
	t.Logf("compared %d keys in %d files, %d differ", keys, len(files), bad)
}
