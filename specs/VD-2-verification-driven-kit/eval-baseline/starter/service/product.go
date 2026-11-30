package service

import "example.com/acme/catalog/repository"

type ProductService struct {
	store repository.ProductStore
}

func NewProductService(store repository.ProductStore) *ProductService {
	return &ProductService{store: store}
}
