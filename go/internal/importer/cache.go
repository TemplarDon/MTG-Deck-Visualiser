package importer

import (
	"context"
	"log/slog"
	"time"

	"github.com/jackc/pgx/v5/pgxpool"
)

// cacheKeep is how long fetch_cache rows are kept.
const cacheKeep = 30 * 24 * time.Hour

// Cache writes every fetch attempt to importer.fetch_cache.
type Cache struct {
	pool *pgxpool.Pool
}

// NewCache returns a Cache that writes to the given pool.
func NewCache(pool *pgxpool.Pool) *Cache {
	return &Cache{pool: pool}
}

// Record inserts one row. A nil Cache does nothing. A failed write is logged and not returned,
// so a cache problem never fails an import. http_status is 0 when no response arrived.
func (c *Cache) Record(ctx context.Context, apiURL, site string, status int, body []byte) {
	if c == nil {
		return
	}
	var text *string
	if body != nil {
		s := string(body)
		text = &s
	}
	_, err := c.pool.Exec(ctx,
		`INSERT INTO importer.fetch_cache (url, site, http_status, body) VALUES ($1, $2, $3, $4)`,
		apiURL, site, status, text)
	if err != nil {
		slog.Warn("fetch cache write failed", "err", err)
	}
}

// PruneOld deletes rows older than 30 days and returns how many were removed.
func (c *Cache) PruneOld(ctx context.Context) (int64, error) {
	tag, err := c.pool.Exec(ctx,
		`DELETE FROM importer.fetch_cache WHERE fetched_at < $1`, time.Now().Add(-cacheKeep))
	if err != nil {
		return 0, err
	}
	return tag.RowsAffected(), nil
}
