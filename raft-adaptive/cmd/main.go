package main

import (
	"io"
	"log"
	"os"

	"raft"

	"github.com/urfave/cli/v2"
)

func main() {
	app := &cli.App{
		Name:  "raft",
		Usage: "A simple Raft implementation",
		Commands: []*cli.Command{
			{
				Name:  "start",
				Usage: "Start the Raft node",
				Action: func(c *cli.Context) error {
					id := c.Int("id")
					conf := c.String("conf")
					writeBatchSize := c.Int("write-batch-size")
					readBatchSize := c.Int("read-batch-size")
					debug := c.Bool("debug")
					asyncLog := c.Bool("async-log")
					cfg := raft.Config{
						HTTPPort:       c.Int("http-port"),
						ID:             id,
						ConfPath:       conf,
						WriteBatchSize: writeBatchSize,
						ReadBatchSize:  readBatchSize,
						Debug:          debug,
						AsyncLog:       asyncLog,
					}

					if c.String("sm") == "pixel" {
						return startPixelNode(cfg, c.Bool("display"), c.Int("fps"), c.String("log-file"))
					}

					r := raft.New(cfg, raft.NewKVStore())
					r.Run()
					return nil
				},
				Flags: []cli.Flag{
					&cli.IntFlag{
						Name:     "id",
						Usage:    "Node ID",
						Required: true,
					},
					&cli.StringFlag{
						Name:  "conf",
						Usage: "Path to config file",
						Value: "cluster.conf",
					},
					&cli.IntFlag{
						Name:  "write-batch-size",
						Usage: "Raft disk write batch size",
						Value: 128,
					},
					&cli.IntFlag{
						Name:  "read-batch-size",
						Usage: "Raft read batch size",
						Value: 128,
					},
					&cli.BoolFlag{
						Name:  "debug",
						Usage: "Enable debug logging",
						Value: false,
					},
					&cli.IntFlag{
						Name:  "http-port",
						Usage: "Port of the stats/batch-control HTTP endpoint (0 = off)",
						Value: 0,
					},
					&cli.BoolFlag{
						Name:  "async-log",
						Usage: "Enable asynchronous disk writes",
						Value: false,
					},
					&cli.StringFlag{
						Name:  "sm",
						Usage: "State machine to run (kv, pixel)",
						Value: "kv",
					},
					&cli.BoolFlag{
						Name:  "display",
						Usage: "Draw the pixel canvas in the terminal (--sm pixel only)",
						Value: true,
					},
					&cli.IntFlag{
						Name:  "fps",
						Usage: "Canvas redraws per second (--display only)",
						Value: 10,
					},
					&cli.StringFlag{
						Name:  "log-file",
						Usage: "Write logs here instead of stdout; required to keep debug logs while displaying",
					},
				},
			},
			{
				Name:  "client",
				Usage: "Run the benchmark client",
				Action: func(c *cli.Context) error {
					conf := c.String("conf")
					workers := c.Int("workers")
					numKeys := c.Int("keys")
					debug := c.Bool("debug")
					workload := 50
					switch c.String("workload") {
					case "ycsb-a":
						workload = 50
					case "ycsb-b":
						workload = 5
					case "ycsb-c":
						workload = 0
					}
					client := NewClient(conf, workers, numKeys, workload, debug)
					client.Run()
					return nil
				},
				Flags: []cli.Flag{
					&cli.StringFlag{
						Name:  "conf",
						Usage: "Path to config file",
						Value: "cluster.conf",
					},
					&cli.IntFlag{
						Name:  "workers",
						Usage: "Number of concurrent workers",
						Value: 1,
					},
					&cli.StringFlag{
						Name:  "workload",
						Usage: "Workload type (ycsb-a, ycsb-b, ycsb-c)",
						Value: "ycsb-a",
					},
					&cli.IntFlag{
						Name:  "keys",
						Usage: "Number of keys to use in benchmark",
						Value: 6,
					},
					&cli.BoolFlag{
						Name:  "debug",
						Usage: "Enable debug logging",
						Value: false,
					},
				},
			},
			{
				Name:  "bench",
				Usage: "Write-only closed-loop load following a schedule; per-second CSV",
				Action: func(c *cli.Context) error {
					sched, err := parseSchedule(c.String("schedule"))
					if err != nil {
						return err
					}
					b := &Bench{Cluster: NewCluster(c.String("conf")), schedule: sched,
						numKeys: c.Int("keys"), out: c.String("out")}
					return b.Run()
				},
				Flags: []cli.Flag{
					&cli.StringFlag{Name: "conf", Value: "cluster.conf"},
					&cli.StringFlag{Name: "schedule", Usage: "seconds:workers,...", Required: true},
					&cli.IntFlag{Name: "keys", Value: 6},
					&cli.StringFlag{Name: "out", Value: "bench_sec.csv"},
				},
			},
			{
				Name:  "paint",
				Usage: "Drive the pixel canvas with colour transition commands",
				Action: func(c *cli.Context) error {
					p := NewPainter(
						c.String("conf"),
						c.String("pattern"),
						c.Int("workers"),
						c.Int("rate"),
						c.Duration("duration"),
					)
					p.Run()
					return nil
				},
				Flags: []cli.Flag{
					&cli.StringFlag{
						Name:  "conf",
						Usage: "Path to config file",
						Value: "cluster.conf",
					},
					&cli.StringFlag{
						Name:  "pattern",
						Usage: "Paint pattern (random, sweep, bounce)",
						Value: "sweep",
					},
					&cli.IntFlag{
						Name:  "workers",
						Usage: "Number of concurrent workers",
						Value: 1,
					},
					&cli.IntFlag{
						Name:  "rate",
						Usage: "Transitions per second across all workers (0 = unlimited)",
						Value: 200,
					},
					&cli.DurationFlag{
						Name:  "duration",
						Usage: "How long to paint (0 = until interrupted)",
						Value: 0,
					},
				},
			},
		},
	}
	if err := app.Run(os.Args); err != nil {
		panic(err)
	}
}

// startPixelNode runs a Raft node whose state machine is the pixel canvas,
// optionally taking over the terminal to draw it. Logging is redirected away
// from stdout while the canvas is on screen, since both share the terminal.
func startPixelNode(cfg raft.Config, display bool, fps int, logFile string) error {
	if logFile != "" {
		f, err := os.OpenFile(logFile, os.O_CREATE|os.O_WRONLY|os.O_APPEND, 0644)
		if err != nil {
			return err
		}
		defer f.Close()
		log.SetOutput(f)
	} else if display {
		log.SetOutput(io.Discard)
	}

	grid := raft.NewPixelGrid()
	node := raft.New(cfg, grid)

	if !display {
		node.Run()
		return nil
	}

	go node.Run()
	node.RunPixelDisplay(grid, fps)
	return nil
}
