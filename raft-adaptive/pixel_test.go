package raft

import (
	"fmt"
	"testing"
)

func TestPixelGridApplyAndQuery(t *testing.T) {
	g := NewPixelGrid()

	g.Apply([]byte("SET 3 7 ff8800"))
	if got := string(g.Query([]byte("GET 3 7"))); got != "ff8800" {
		t.Fatalf("GET 3 7 = %q, want %q", got, "ff8800")
	}
	// A later transition on the same pixel wins.
	g.Apply([]byte("SET 3 7 0000ff"))
	if got := string(g.Query([]byte("GET 3 7"))); got != "0000ff" {
		t.Fatalf("GET 3 7 = %q, want %q", got, "0000ff")
	}
	// Untouched pixels stay black.
	if got := string(g.Query([]byte("GET 0 0"))); got != "000000" {
		t.Fatalf("GET 0 0 = %q, want %q", got, "000000")
	}
}

func TestPixelGridRejectsBadCommands(t *testing.T) {
	bad := []string{
		"SET 64 0 ffffff",   // x out of range
		"SET 0 64 ffffff",   // y out of range
		"SET -1 0 ffffff",   // negative
		"SET 0 0 fff",       // short colour
		"SET 0 0 gggggg",    // not hex
		"SET 0 0",           // missing colour
		"SET 0 0 ffffff ff", // trailing junk
		"DELETE 0 0",        // unknown verb
		"",                  // empty
	}

	g := NewPixelGrid()
	before, _ := g.Snapshot()
	for _, cmd := range bad {
		g.Apply([]byte(cmd))
	}
	after, applied := g.Snapshot()

	if applied != 0 {
		t.Errorf("applied = %d, want 0 after only invalid commands", applied)
	}
	if hashPixels(before) != hashPixels(after) {
		t.Error("canvas changed after applying only invalid commands")
	}
}

// The whole point of the canvas is that the same committed log produces the
// same picture everywhere, and a different log order does not.
func TestPixelGridIsDeterministicInLogOrder(t *testing.T) {
	cmds := []string{
		"SET 1 1 ff0000",
		"SET 2 2 00ff00",
		"SET 1 1 0000ff",
		"SET 5 9 abcdef",
	}

	a, b := NewPixelGrid(), NewPixelGrid()
	for _, cmd := range cmds {
		a.Apply([]byte(cmd))
		b.Apply([]byte(cmd))
	}
	pa, _ := a.Snapshot()
	pb, _ := b.Snapshot()
	if hashPixels(pa) != hashPixels(pb) {
		t.Fatal("same command order produced different canvases")
	}

	// Swapping the two writes to pixel (1,1) must change the result.
	reordered := []string{cmds[2], cmds[1], cmds[0], cmds[3]}
	c := NewPixelGrid()
	for _, cmd := range reordered {
		c.Apply([]byte(cmd))
	}
	pc, _ := c.Snapshot()
	if hashPixels(pa) == hashPixels(pc) {
		t.Fatal("reordering conflicting writes produced the same canvas")
	}
}

func TestPixelGridQueryHash(t *testing.T) {
	g := NewPixelGrid()
	for i := 0; i < 5; i++ {
		g.Apply([]byte(fmt.Sprintf("SET %d %d 112233", i, i)))
	}

	pixels, applied := g.Snapshot()
	want := fmt.Sprintf("%x %d", hashPixels(pixels), applied)
	if got := string(g.Query([]byte("GET HASH"))); got != want {
		t.Fatalf("GET HASH = %q, want %q", got, want)
	}
	if applied != 5 {
		t.Fatalf("applied = %d, want 5", applied)
	}
}

func TestParseColor(t *testing.T) {
	tests := []struct {
		in   string
		want Color
		ok   bool
	}{
		{"ff8800", Color{0xff, 0x88, 0x00}, true},
		{"#ff8800", Color{0xff, 0x88, 0x00}, true},
		{"000000", Color{0, 0, 0}, true},
		{"FFFFFF", Color{0xff, 0xff, 0xff}, true},
		{"fff", Color{}, false},
		{"gggggg", Color{}, false},
		{"", Color{}, false},
	}

	for _, tt := range tests {
		got, ok := ParseColor(tt.in)
		if ok != tt.ok || got != tt.want {
			t.Errorf("ParseColor(%q) = %v, %v; want %v, %v", tt.in, got, ok, tt.want, tt.ok)
		}
	}
}

func TestColorHexRoundTrip(t *testing.T) {
	for _, c := range []Color{{0, 0, 0}, {255, 255, 255}, {1, 128, 254}} {
		got, ok := ParseColor(c.Hex())
		if !ok || got != c {
			t.Errorf("round trip of %v via %q = %v, %v", c, c.Hex(), got, ok)
		}
	}
}
