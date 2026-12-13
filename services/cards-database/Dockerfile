# cards-database: card lookup API. Built from the repo root so libs/ is in reach.
FROM golang:1.26-alpine AS build
WORKDIR /src
COPY go.mod go.sum ./
RUN go mod download
COPY libs ./libs
COPY services/cards-database ./services/cards-database
RUN CGO_ENABLED=0 go build -trimpath -ldflags="-s -w" -o /out/service ./services/cards-database

FROM gcr.io/distroless/static-debian12:nonroot
COPY --from=build /out/service /service
USER nonroot
ENTRYPOINT ["/service"]
