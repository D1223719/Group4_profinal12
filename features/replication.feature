Feature: PIT-safe high-dividend ETF replication
  The strategy must use only historical observations available at the signal
  date and must keep the signal and simulated execution dates separate.

  Scenario: A dividend not yet available on the signal date is excluded
    Given the signal date is 2024-06-03
    And a positive dividend has a PIT candidate availability date of 2024-06-03
    When the dividend-yield signal is calculated
    Then that dividend is not included in the 12-month yield
    And it cannot make the security eligible for selection
    # Implemented by tests.test_signals.DividendYieldTests.test_pit_is_strictly_before_signal_and_weights_are_yield_weighted

  Scenario: A later-delisted security remains eligible on a historical date
    Given a security has a qualifying TSE quote on the historical signal date
    And it has no quote in a later period
    When the historical universe is built from that signal-date snapshot
    Then eligibility is based on the historical quote, not current survival
    # Implemented by tests.test_signals.UniverseTests.test_universe_is_historical_and_uses_top_market_cap

  Scenario: Signal and execution occur on different trading dates
    Given a rebalance signal is generated after the 2017-12-29 close
    When the next available trading date is 2018-01-02
    Then the signal date is 2017-12-29
    And the execution proxy date is 2018-01-02
    # Implemented by tests.test_backtest.BacktestTests.test_signal_date_precedes_execution_and_cost_is_charged

  Scenario: One risk-adjusted momentum portfolio is used
    Given the selected 50 stocks have trailing return and volatility data
    When the single strategy builds target weights
    Then weights are proportional to positive return-to-volatility scores
    And no individual target weight exceeds 8%
    And the target weights sum to 100%
