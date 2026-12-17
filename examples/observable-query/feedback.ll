declare void @__quantum__qis__x__body(ptr)
declare void @__quantum__qis__mz__body(ptr, ptr)
declare i1 @__quantum__rt__read_result(ptr)
declare void @__quantum__rt__bool_record_output(i1, ptr)
declare void @submit_measurements_ui64(i64, i64, i64, i64, i64)
declare i1 @query_observable_ui64(i64, i64, i64)

define void @feedback() #0 {
entry:
  call void @__quantum__qis__mz__body(ptr null, ptr null)
  call void @__quantum__qis__mz__body(ptr inttoptr (i64 1 to ptr), ptr inttoptr (i64 1 to ptr))
  %check = call i1 @__quantum__rt__read_result(ptr null)
  %raw = call i1 @__quantum__rt__read_result(ptr inttoptr (i64 1 to ptr))
  %low = zext i1 %check to i64
  %wide = zext i1 %raw to i64
  %high = shl i64 %wide, 1
  %bits = or i64 %low, %high
  call void @submit_measurements_ui64(i64 0, i64 2, i64 %bits, i64 11, i64 4294967297)
  %flip = call i1 @query_observable_ui64(i64 0, i64 7, i64 4294967297)
  %corrected = xor i1 %raw, %flip
  br i1 %corrected, label %apply, label %finish
apply:
  call void @__quantum__qis__x__body(ptr null)
  br label %finish
finish:
  call void @__quantum__rt__bool_record_output(i1 %corrected, ptr null)
  %late = call i1 @query_observable_ui64(i64 0, i64 8, i64 4294967297)
  call void @__quantum__rt__bool_record_output(i1 %late, ptr null)
  ret void
}
attributes #0 = { "entry_point" "qir_profiles"="adaptive_profile" "required_num_qubits"="2" "required_num_results"="2" }
