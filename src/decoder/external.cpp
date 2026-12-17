#include "qsbit/contracts/decoder.hpp"
#include "qsbit/decoder.hpp"
#include "qsbit/error.hpp"
#include <algorithm>
#include <limits>

namespace qsbit {
std::optional<std::uint32_t> DecoderSystem::external_access(std::uint32_t core,
                                                            const DecoderCommand &command, Tick now,
                                                            Epoch epoch) {
  const auto decoder = std::visit([](const auto &op) { return op.decoder; }, command);
  const auto key = std::pair{core, decoder};
  const auto current = queries_.find(key);
  const bool ready = current != queries_.end() && current->second.flip.has_value();
  if (const auto *read = std::get_if<DecoderRead>(&command)) {
    if (read->kind == DecoderReadKind::Count)
      return 1;
    if (read->kind == DecoderReadKind::Status)
      return current == queries_.end() ? 0U
             : ready                   ? contract::decoder::Ready
                                       : contract::decoder::Busy;
    require(ready, ErrorCode::Protocol, "observable read before response");
    return read->kind == DecoderReadKind::Low ? static_cast<unsigned>(*current->second.flip) : 0U;
  }
  if (std::holds_alternative<DecoderConsume>(command)) {
    require(ready, ErrorCode::Protocol, "no observable response to consume");
    const auto &query = current->second;
    trace_.emit(
        {now, epoch, query.id, core,
         DecoderEvent{DecoderEventKind::ResultConsumed,
                      {decoder, 0, 0, 0, 0, query.target.instance, query.target.observable}}});
    queries_.erase(current);
    return 0;
  }
  require(next_ != std::numeric_limits<Id>::max(), ErrorCode::Capacity,
          "decoder request id overflow");
  const auto &backend = *config_.external;
  const auto submit = [&](const auto &payload) {
    return backend.accept({now, epoch, next_, core, payload});
  };
  if (const auto *query = std::get_if<DecoderQuery>(&command)) {
    require(current == queries_.end(), ErrorCode::Protocol, "previous query not consumed");
    require(backend.observables.at(decoder).contains(query->observable), ErrorCode::InvalidOperand,
            "unknown observable");
    if (!submit(*query))
      return std::nullopt;
    queries_.emplace(key, OpenQuery{next_, *query, {}});
    trace_.emit({now, epoch, next_, core,
                 DecoderEvent{DecoderEventKind::QuerySubmitted,
                              {decoder, 0, 0, 0, 0, query->instance, query->observable}}});
  } else if (const auto *packet = std::get_if<DecoderSubmit>(&command)) {
    if (!submit(*packet))
      return std::nullopt;
    trace_.emit({now, epoch, next_, core,
                 DecoderEvent{DecoderEventKind::RequestSubmitted,
                              {decoder, packet->tag, 0, 0, 0, packet->instance}}});
  } else {
    const auto &reset = std::get<DecoderReset>(command);
    if (!submit(reset))
      return std::nullopt;
    queries_.erase(key);
    event(now, epoch, DecoderEventKind::Reset, next_, core, decoder, reset.tag);
  }
  ++next_;
  external_dirty_ = true;
  return 0;
}

void DecoderSystem::external_step(Tick now, Epoch epoch) {
  if (!external_dirty_ && (!external_wakeup_ || now < *external_wakeup_))
    return;
  const auto progress = config_.external->advance(now);
  require(!progress.next_tick || *progress.next_tick > now, ErrorCode::BackendFailure,
          "external decoder wakeup must be in the future");
  for (const auto &response : progress.responses) {
    const auto found = std::find_if(queries_.begin(), queries_.end(), [&](const auto &entry) {
      return entry.second.id == response.request;
    });
    require(found != queries_.end() && !found->second.flip.has_value(), ErrorCode::Protocol,
            "stale, unknown or duplicate decoder response");
    const auto &[core, decoder] = found->first;
    auto &q = found->second;
    q.flip = response.flip;
    trace_.emit({now, epoch, q.id, core,
                 DecoderEvent{DecoderEventKind::ResultReturned,
                              {decoder, 0, 0, 0, 0, q.target.instance, q.target.observable}}});
  }
  external_dirty_ = false;
  external_wakeup_ = progress.next_tick;
}
} // namespace qsbit
