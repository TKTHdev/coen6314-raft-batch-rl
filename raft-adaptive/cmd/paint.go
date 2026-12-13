package main

import (
	"context"
	"fmt"
	"math"
	"math/rand"
	"sync"
	"sync/atomic"
	"time"

	r "raft"
)

// Painter drives the pixel canvas by submitting colour transition commands to
// the cluster. Every command is fully determined on the client side, so the
// resulting picture depends only on the committed log order.
type Painter struct {
	*Cluster
	pattern  string
	workers  int
	rate     int           // commands per second across all workers, 0 = unlimited
	duration time.Duration // 0 = until interrupted

	step atomic.Uint64
	ok   atomic.Uint64
	fail atomic.Uint64
}

func NewPainter(confPath, pattern string, workers, rate int, duration time.Duration) *Painter {
	return &Painter{
		Cluster:  NewCluster(confPath),
		pattern:  pattern,
		workers:  workers,
		rate:     rate,
		duration: duration,
	}
}

func (p *Painter) Run() {
	fmt.Printf("[Painter] Peers: %v\n", p.peers)
	fmt.Printf("[Painter] Pattern: %s, Workers: %d, Rate: %s, Duration: %s\n",
		p.pattern, p.workers, rateLabel(p.rate), durationLabel(p.duration))

	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	if p.duration > 0 {
		var stop context.CancelFunc
		ctx, stop = context.WithTimeout(ctx, p.duration)
		defer stop()
	}

	var tick <-chan time.Time
	if p.rate > 0 {
		ticker := time.NewTicker(time.Second / time.Duration(p.rate))
		defer ticker.Stop()
		tick = ticker.C
	}

	var wg sync.WaitGroup
	for i := 0; i < p.workers; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			p.worker(ctx, tick)
		}()
	}

	go p.report(ctx)
	wg.Wait()

	fmt.Printf("\n[Painter] Done. %d transitions committed, %d failed.\n", p.ok.Load(), p.fail.Load())
}

func (p *Painter) worker(ctx context.Context, tick <-chan time.Time) {
	for {
		if tick != nil {
			select {
			case <-ctx.Done():
				return
			case <-tick:
			}
		} else {
			select {
			case <-ctx.Done():
				return
			default:
			}
		}

		step := p.step.Add(1) - 1
		if _, ok := p.Execute(p.command(step)); ok {
			p.ok.Add(1)
		} else {
			p.fail.Add(1)
		}
	}
}

func (p *Painter) report(ctx context.Context) {
	ticker := time.NewTicker(time.Second)
	defer ticker.Stop()
	var prev uint64
	for {
		select {
		case <-ctx.Done():
			return
		case <-ticker.C:
			done := p.ok.Load()
			fmt.Printf("\r[Painter] committed %d (%d/s), failed %d   ", done, done-prev, p.fail.Load())
			prev = done
		}
	}
}

// command builds the colour transition for a given step. Only SET is used: the
// client fully determines the pixel and its new colour, so every node that
// applies the entry reaches the same state.
func (p *Painter) command(step uint64) []byte {
	var x, y int
	var c r.Color

	switch p.pattern {
	case "sweep":
		// Raster scan across the canvas, with the hue advancing per pass so
		// each sweep repaints the picture in a new colour.
		i := step % (r.GridSize * r.GridSize)
		pass := step / (r.GridSize * r.GridSize)
		x = int(i % r.GridSize)
		y = int(i / r.GridSize)
		c = hsvToRGB(math.Mod(float64(pass)*37, 360), 0.85, 1)

	case "bounce":
		// A pixel bouncing around the canvas, leaving a colour trail.
		x = triangle(step, r.GridSize-1)
		y = triangle(step*3/5, r.GridSize-1)
		c = hsvToRGB(math.Mod(float64(step)/3, 360), 0.9, 1)

	default: // "random"
		x = rand.Intn(r.GridSize)
		y = rand.Intn(r.GridSize)
		c = r.Color{R: uint8(rand.Intn(256)), G: uint8(rand.Intn(256)), B: uint8(rand.Intn(256))}
	}

	return []byte(fmt.Sprintf("SET %d %d %s", x, y, c.Hex()))
}

// triangle maps a monotonically increasing step onto a value that walks up to
// max and back down again, so motion stays inside the canvas.
func triangle(step uint64, max int) int {
	period := uint64(2 * max)
	m := step % period
	if m > uint64(max) {
		return int(period - m)
	}
	return int(m)
}

func hsvToRGB(h, s, v float64) r.Color {
	c := v * s
	x := c * (1 - math.Abs(math.Mod(h/60, 2)-1))
	m := v - c

	var rf, gf, bf float64
	switch {
	case h < 60:
		rf, gf, bf = c, x, 0
	case h < 120:
		rf, gf, bf = x, c, 0
	case h < 180:
		rf, gf, bf = 0, c, x
	case h < 240:
		rf, gf, bf = 0, x, c
	case h < 300:
		rf, gf, bf = x, 0, c
	default:
		rf, gf, bf = c, 0, x
	}

	return r.Color{
		R: uint8((rf + m) * 255),
		G: uint8((gf + m) * 255),
		B: uint8((bf + m) * 255),
	}
}

func rateLabel(rate int) string {
	if rate <= 0 {
		return "unlimited"
	}
	return fmt.Sprintf("%d/s", rate)
}

func durationLabel(d time.Duration) string {
	if d <= 0 {
		return "until interrupted"
	}
	return d.String()
}
