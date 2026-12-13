package raft

import (
	"hash/fnv"
	"strconv"
	"strings"
	"sync"
)

// GridSize is the width and the height of the pixel canvas.
const GridSize = 64

// Color is a 24-bit RGB pixel value.
type Color struct{ R, G, B uint8 }

// PixelGrid is a GridSize x GridSize canvas used as a Raft state machine.
//
// Every committed log entry carries a colour transition command, so applying
// the same log on every node must produce the same picture. Divergence between
// nodes is therefore directly visible on screen.
//
// Write path (through the Raft log):
//
//	SET <x> <y> <RRGGBB>   paint one pixel with the given colour
//
// Read path (quorum read, no log entry):
//
//	GET <x> <y>            current colour of one pixel, as RRGGBB
//	GET HASH               "<fnv1a-64 of the canvas> <applied count>"
type PixelGrid struct {
	mu      sync.RWMutex
	pixels  []Color
	applied uint64 // number of transitions applied, monotonically increasing
}

func NewPixelGrid() *PixelGrid {
	return &PixelGrid{pixels: make([]Color, GridSize*GridSize)}
}

func (g *PixelGrid) Apply(cmd []byte) []byte {
	parts := splitCommand(string(cmd))
	if len(parts) != 4 || parts[0] != "SET" {
		return nil
	}
	x, y, ok := parsePoint(parts[1], parts[2])
	if !ok {
		return nil
	}
	c, ok := ParseColor(parts[3])
	if !ok {
		return nil
	}

	g.mu.Lock()
	g.pixels[y*GridSize+x] = c
	g.applied++
	g.mu.Unlock()
	return nil
}

func (g *PixelGrid) Query(cmd []byte) []byte {
	parts := splitCommand(string(cmd))
	if len(parts) < 2 || parts[0] != "GET" {
		return nil
	}

	if len(parts) == 2 && parts[1] == "HASH" {
		pixels, applied := g.Snapshot()
		sum := strconv.FormatUint(hashPixels(pixels), 16)
		return []byte(sum + " " + strconv.FormatUint(applied, 10))
	}

	if len(parts) != 3 {
		return nil
	}
	x, y, ok := parsePoint(parts[1], parts[2])
	if !ok {
		return nil
	}
	g.mu.RLock()
	c := g.pixels[y*GridSize+x]
	g.mu.RUnlock()
	return []byte(c.Hex())
}

// Snapshot returns a copy of the canvas together with the number of
// transitions applied to it, both taken under the same lock.
func (g *PixelGrid) Snapshot() ([]Color, uint64) {
	g.mu.RLock()
	defer g.mu.RUnlock()
	pixels := make([]Color, len(g.pixels))
	copy(pixels, g.pixels)
	return pixels, g.applied
}

func hashPixels(pixels []Color) uint64 {
	h := fnv.New64a()
	buf := make([]byte, 3)
	for _, c := range pixels {
		buf[0], buf[1], buf[2] = c.R, c.G, c.B
		h.Write(buf)
	}
	return h.Sum64()
}

func parsePoint(xs, ys string) (int, int, bool) {
	x, err := strconv.Atoi(xs)
	if err != nil || x < 0 || GridSize <= x {
		return 0, 0, false
	}
	y, err := strconv.Atoi(ys)
	if err != nil || y < 0 || GridSize <= y {
		return 0, 0, false
	}
	return x, y, true
}

// ParseColor reads a colour written as RRGGBB, optionally prefixed with '#'.
func ParseColor(s string) (Color, bool) {
	s = strings.TrimPrefix(s, "#")
	if len(s) != 6 {
		return Color{}, false
	}
	v, err := strconv.ParseUint(s, 16, 32)
	if err != nil {
		return Color{}, false
	}
	return Color{R: uint8(v >> 16), G: uint8(v >> 8), B: uint8(v)}, true
}

func (c Color) Hex() string {
	const digits = "0123456789abcdef"
	buf := []byte{
		digits[c.R>>4], digits[c.R&0xf],
		digits[c.G>>4], digits[c.G&0xf],
		digits[c.B>>4], digits[c.B&0xf],
	}
	return string(buf)
}
