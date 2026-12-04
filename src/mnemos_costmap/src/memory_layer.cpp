#include <algorithm>
#include <chrono>
#include <cmath>
#include <mutex>
#include <optional>
#include <string>

#include "nav2_costmap_2d/layer.hpp"
#include "nav2_costmap_2d/cost_values.hpp"
#include "nlohmann/json.hpp"
#include "pluginlib/class_list_macros.hpp"
#include "std_msgs/msg/string.hpp"

namespace mnemos_costmap
{
class MemoryLayer : public nav2_costmap_2d::Layer
{
  using Steady = std::chrono::steady_clock;
  struct Region
  {
    double x, y;
    unsigned char cost;
    Steady::time_point deadline;
  };

  // One robot-width neighborhood around the recorded intervention.
  static constexpr double radius = 0.55;
  std::string session_;
  std::mutex mutex_;
  std::optional<Region> pending_, painted_;
  rclcpp::Subscription<std_msgs::msg::String>::SharedPtr subscription_;

  std::optional<Region> decode(const std::string & data)
  {
    const auto msg = nlohmann::json::parse(data);
    if (msg.at("action") != "raise_local_cost" || msg.at("validation_enabled") != true ||
      msg.at("validation_status") != "valid" || msg.at("map_session_id") != session_ ||
      msg.at("episode_id").get<std::string>().empty() ||
      msg.at("frame_id") != layered_costmap_->getGlobalFrameID()) {
      return {};
    }
    const double x = msg.at("map_x"), y = msg.at("map_y"), bias = msg.at("cost_bias");
    const double now = std::chrono::duration<double>(
      std::chrono::system_clock::now().time_since_epoch()).count();
    const double remaining = msg.at("expires_at").get<double>() - now;
    if (!std::isfinite(x) || !std::isfinite(y) || !(bias > 0 && bias <= 0.35) ||
      !(remaining > 0 && remaining <= 2.0)) {
      return {};
    }
    return Region{x, y, static_cast<unsigned char>(std::ceil(252 * bias)),
      Steady::now() + std::chrono::duration_cast<Steady::duration>(
        std::chrono::duration<double>(remaining))};
  }

  void onInitialize() override
  {
    auto node = node_.lock();
    declareParameter("memory_enabled", rclcpp::ParameterValue(false));
    declareParameter("memory_session", rclcpp::ParameterValue(std::string("")));
    enabled_ = node->get_parameter(getFullName("memory_enabled")).as_bool();
    session_ = node->get_parameter(getFullName("memory_session")).as_string();
    current_ = true;
    if (!enabled_ || session_.empty()) {return;}
    rclcpp::SubscriptionOptions options;
    options.callback_group = callback_group_;
    subscription_ = node->create_subscription<std_msgs::msg::String>(
      "/mnemos/memory_advice", 1, [this](std_msgs::msg::String::ConstSharedPtr msg) {
        std::lock_guard<std::mutex> lock(mutex_);
        try {
          pending_ = decode(msg->data);
        } catch (const nlohmann::json::exception &) {
          pending_.reset();
        }
      }, options);
  }

public:
  void reset() override
  {
    std::lock_guard<std::mutex> lock(mutex_);
    pending_.reset();
  }
  void deactivate() override {reset();}
  bool isClearable() override {return true;}

  void updateBounds(double, double, double, double * xmin, double * ymin,
    double * xmax, double * ymax) override
  {
    std::lock_guard<std::mutex> lock(mutex_);
    if (pending_ && Steady::now() >= pending_->deadline) {pending_.reset();}
    // Request recomposition of the old footprint as well as the new one.
    // Earlier layers rebuild those cells from their own current observations.
    for (const auto & region : {painted_, pending_}) {
      if (!region) {continue;}
      *xmin = std::min(*xmin, region->x - radius);
      *ymin = std::min(*ymin, region->y - radius);
      *xmax = std::max(*xmax, region->x + radius);
      *ymax = std::max(*ymax, region->y + radius);
    }
    painted_ = pending_;
  }

  void updateCosts(nav2_costmap_2d::Costmap2D & grid, int min_i, int min_j,
    int max_i, int max_j) override
  {
    // Only the costmap update thread accesses painted_.
    if (!painted_) {return;}
    for (int j = min_j; j < max_j; ++j) {
      for (int i = min_i; i < max_i; ++i) {
        if (grid.getCost(i, j) != nav2_costmap_2d::FREE_SPACE) {continue;}
        double x, y;
        grid.mapToWorld(i, j, x, y);
        if (std::hypot(x - painted_->x, y - painted_->y) <= radius) {
          grid.setCost(i, j, painted_->cost);
        }
      }
    }
  }
};
}  // namespace mnemos_costmap

PLUGINLIB_EXPORT_CLASS(mnemos_costmap::MemoryLayer, nav2_costmap_2d::Layer)
