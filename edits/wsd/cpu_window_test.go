package main

import "testing"

func TestCPUSamplerIgnoresTinyWindows(t *testing.T) {
	var s telemetrySampler
	s.readCPU()
	s.lastCPUPct = 12.3
	work, total := s.prevWork, s.prevTotal
	for i := 0; i < 20; i++ {
		if got := s.readCPU(); got != 12.3 {
			t.Fatalf("tiny window gave %v", got)
		}
	}
	if s.prevWork != work || s.prevTotal != total {
		t.Fatal("tiny window moved the baseline")
	}
}
