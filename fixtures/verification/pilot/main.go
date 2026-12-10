package pilot

import (
	"example.com/verification/pilot/domain"
	"example.com/verification/pilot/gen"
	"example.com/verification/pilot/service"
	"example.com/verification/pilot/transport/grpc"
)

type labels struct{}

func (labels) Label() string { return gen.Label }

func NewProduct(id string) domain.Product {
	handler := grpc.Handler{Catalog: service.Catalog{Labels: labels{}}}
	return handler.Product(id)
}
