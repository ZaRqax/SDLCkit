package service

import (
	"example.com/verification/pilot/domain"
	"example.com/verification/pilot/repository"
)

type Catalog struct {
	Labels repository.Catalog
}

func (c Catalog) Product(id string) domain.Product {
	return domain.Product{ID: id, SKU: c.Labels.Label()}
}
