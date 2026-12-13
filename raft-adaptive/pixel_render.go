package raft

import (
	"bufio"
	"bytes"
	"fmt"
	"os"
	"os/signal"
	"strconv"
	"syscall"
	"time"
)

// The canvas is drawn with the upper half block character: the foreground
// colour paints the even pixel row, the background colour the odd one. A
// 64x64 canvas therefore occupies 64 columns x 32 rows, which is roughly
// square given the 1:2 aspect ratio of a terminal cell.
const upperHalfBlock = "▀"

const (
	escHome        = "\x1b[H"
	escReset       = "\x1b[0m"
	escClearLine   = "\x1b[K"
	escClearScreen = "\x1b[2J"
	escHideCursor  = "\x1b[?25l"
	escShowCursor  = "\x1b[?25h"
	escAltScreen   = "\x1b[?1049h"
	escMainScreen  = "\x1b[?1049l"
)

// RunPixelDisplay repaints the canvas and this node's Raft status to the
// terminal until the process exits. It takes over the screen, so debug logging
// must be sent somewhere other than stdout before calling it.
//
// It blocks; run the Raft loop in another goroutine.
func (r *Raft) RunPixelDisplay(g *PixelGrid, fps int) {
	if fps <= 0 {
		fps = 10
	}

	out := bufio.NewWriterSize(os.Stdout, 1<<20)
	fmt.Fprint(out, escAltScreen+escHideCursor+escClearScreen)
	out.Flush()
	restore := func() { fmt.Print(escReset + escShowCursor + escMainScreen) }

	sig := make(chan os.Signal, 1)
	signal.Notify(sig, os.Interrupt, syscall.SIGTERM)
	go func() {
		<-sig
		restore()
		os.Exit(0)
	}()
	defer restore()

	ticker := time.NewTicker(time.Second / time.Duration(fps))
	defer ticker.Stop()

	var buf bytes.Buffer
	for range ticker.C {
		pixels, applied := g.Snapshot()

		buf.Reset()
		buf.WriteString(escHome)
		renderHeader(&buf, r.Status(), applied, hashPixels(pixels))
		renderGrid(&buf, pixels)
		renderFooter(&buf)

		out.Write(buf.Bytes())
		out.Flush()
	}
}

func renderHeader(buf *bytes.Buffer, st Status, applied uint64, hash uint64) {
	roleColour := "\x1b[33m" // CANDIDATE
	switch st.State {
	case "LEADER":
		roleColour = "\x1b[32m"
	case "FOLLOWER":
		roleColour = "\x1b[36m"
	}

	leader := "none"
	if st.LeaderID != -1 {
		leader = strconv.Itoa(st.LeaderID)
	}

	fmt.Fprintf(buf, "  \x1b[1mTKT-Raft\x1b[0m  %dx%d pixel canvas%s\n", GridSize, GridSize, escClearLine)
	fmt.Fprintf(buf, "  Node \x1b[1m%d\x1b[0m   Term %d   %s%s%s   leader %s%s\n",
		st.ID, st.Term, roleColour, st.State, escReset, leader, escClearLine)
	fmt.Fprintf(buf, "  commit %d   applied %d   transitions %d   \x1b[1mhash %016x\x1b[0m%s\n",
		st.CommitIndex, st.LastApplied, applied, hash, escClearLine)
	fmt.Fprintf(buf, "%s\n", escClearLine)
}

func renderGrid(buf *bytes.Buffer, pixels []Color) {
	var curFg, curBg Color
	haveColour := false

	for row := 0; row < GridSize; row += 2 {
		buf.WriteString("  ")
		for x := 0; x < GridSize; x++ {
			top := pixels[row*GridSize+x]
			bottom := pixels[(row+1)*GridSize+x]
			// Emit an escape only when the colour actually changes; solid
			// regions then cost one byte per cell instead of ~40.
			if !haveColour || top != curFg {
				writeColourEsc(buf, 38, top)
				curFg = top
			}
			if !haveColour || bottom != curBg {
				writeColourEsc(buf, 48, bottom)
				curBg = bottom
			}
			haveColour = true
			buf.WriteString(upperHalfBlock)
		}
		buf.WriteString(escReset + escClearLine + "\n")
		haveColour = false // the reset above dropped both colours
	}
}

func renderFooter(buf *bytes.Buffer) {
	fmt.Fprintf(buf, "%s\n", escClearLine)
	fmt.Fprintf(buf, "  Same picture and same hash on every node == consistent state machine.%s\n", escClearLine)
}

// writeColourEsc appends an SGR truecolour escape; layer is 38 for the
// foreground and 48 for the background.
func writeColourEsc(buf *bytes.Buffer, layer int, c Color) {
	var scratch [24]byte // longest form is "\x1b[48;2;255;255;255m" (19 bytes)
	b := scratch[:0]
	b = append(b, "\x1b["...)
	b = strconv.AppendInt(b, int64(layer), 10)
	b = append(b, ";2;"...)
	b = strconv.AppendUint(b, uint64(c.R), 10)
	b = append(b, ';')
	b = strconv.AppendUint(b, uint64(c.G), 10)
	b = append(b, ';')
	b = strconv.AppendUint(b, uint64(c.B), 10)
	b = append(b, 'm')
	buf.Write(b)
}
