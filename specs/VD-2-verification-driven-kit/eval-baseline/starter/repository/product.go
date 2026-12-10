package repository

import (
	"context"
	"errors"
)

var ErrProductNotFound = errors.New("product not found")

type ProductRow struct {
	ID    string
	SKU   string
	Name  string
	Price int64
}

type ProductStore interface {
	FindProduct(ctx context.Context, id string) (ProductRow, error)
}

type MemoryProductStore struct {
	rows map[string]ProductRow
}

func NewMemoryProductStore(rows map[string]ProductRow) *MemoryProductStore {
	return &MemoryProductStore{rows: rows}
}

func (s *MemoryProductStore) FindProduct(ctx context.Context, id string) (ProductRow, error) {
	if err := ctx.Err(); err != nil {
		return ProductRow{}, err
	}
	row, ok := s.rows[id]
	if !ok {
		return ProductRow{}, ErrProductNotFound
	}
	return row, nil
}
