package grpc

import (
	"example.com/verification/pilot/domain"
	"example.com/verification/pilot/service"
)

type Handler struct {
	Catalog service.Catalog
}

func (h Handler) Product(id string) domain.Product {
	return h.Catalog.Product(id)
}
