#pragma once

#include "qsbit/decoder/mmio.hpp"
#include "qsbit/time.hpp"
#include <cstdint>
#include <functional>
#include <map>
#include <optional>
#include <set>
#include <variant>
#include <vector>

namespace qsbit {
struct DecoderMessage {
  Tick tick;
  Epoch epoch;
  Id id;
  std::uint32_t core;
  std::variant<DecoderSubmit, DecoderQuery, DecoderReset> payload;
};
struct DecoderResponse {
  Id request;
  bool flip;
};
struct DecoderProgress {
  std::optional<Tick> next_tick;
  std::vector<DecoderResponse> responses;
};
struct ExternalDecoderConfig {
  std::map<std::uint32_t, std::set<std::uint32_t>> observables;
  // Refused messages have no side effects. Progress commits after all memory edges.
  std::function<bool(const DecoderMessage &)> accept;
  std::function<DecoderProgress(Tick)> advance;
  std::function<void()> restart;
};
} // namespace qsbit
