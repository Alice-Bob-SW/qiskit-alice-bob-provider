; ModuleID = 'LLVMDialectModule'
source_filename = "LLVMDialectModule"

%qreg = type opaque
%Array = type opaque
%Qubit = type opaque

@qpu_value = internal constant [4 x i8] c"qpp\00"
@qpu = internal constant [4 x i8] c"qpu\00"

declare i8* @malloc(i64 %0)

declare void @free(i8* %0)

declare void @__quantum__rt__set_external_qreg(%qreg* %0)

declare void @__quantum__rt__qubit_release_array(%Array* %0)

declare void @__quantum__qis__h__body(%Qubit* %0)

declare i8* @__quantum__rt__array_get_element_ptr_1d(%Array* %0, i64 %1)

declare %Array* @__quantum__rt__qubit_allocate_array(i64 %0)

declare void @__quantum__rt__finalize()

declare void @__quantum__rt__set_config_parameter(i8* %0, i8* %1)

declare i32 @__quantum__rt__initialize(i32 %0, i8** %1)

define i32 @main(i32 %0, i8** %1) #0 {
  call void @__quantum__rt__set_config_parameter(i8* getelementptr inbounds ([4 x i8], [4 x i8]* @qpu, i64 0, i64 0), i8* getelementptr inbounds ([4 x i8], [4 x i8]* @qpu_value, i64 0, i64 0))
  %3 = call i32 @__quantum__rt__initialize(i32 %0, i8** %1)
  %4 = call i32 @__internal_mlir_while()
  call void @__quantum__rt__finalize()
  ret i32 %4
}

define i32 @__internal_mlir_while() {
  %1 = alloca i32, i64 ptrtoint (i32* getelementptr (i32, i32* null, i64 1) to i64), align 4
  %2 = insertvalue { i32*, i32*, i64 } undef, i32* %1, 0
  %3 = insertvalue { i32*, i32*, i64 } %2, i32* %1, 1
  %4 = insertvalue { i32*, i32*, i64 } %3, i64 0, 2
  %5 = extractvalue { i32*, i32*, i64 } %4, 1
  store i32 5, i32* %5, align 4
  %6 = alloca i32, i64 ptrtoint (i32* getelementptr (i32, i32* null, i64 1) to i64), align 4
  %7 = insertvalue { i32*, i32*, i64 } undef, i32* %6, 0
  %8 = insertvalue { i32*, i32*, i64 } %7, i32* %6, 1
  %9 = insertvalue { i32*, i32*, i64 } %8, i64 0, 2
  %10 = extractvalue { i32*, i32*, i64 } %9, 1
  store i32 0, i32* %10, align 4
  %11 = call %Array* @__quantum__rt__qubit_allocate_array(i64 1)
  %12 = call i8* @__quantum__rt__array_get_element_ptr_1d(%Array* %11, i64 0)
  %13 = bitcast i8* %12 to %Qubit**
  %14 = load %Qubit*, %Qubit** %13, align 8
  br label %15

15:                                               ; preds = %21, %0
  %16 = extractvalue { i32*, i32*, i64 } %9, 1
  %17 = load i32, i32* %16, align 4
  %18 = extractvalue { i32*, i32*, i64 } %4, 1
  %19 = load i32, i32* %18, align 4
  %20 = icmp slt i32 %17, %19
  br i1 %20, label %21, label %26

21:                                               ; preds = %15
  call void @__quantum__qis__h__body(%Qubit* %14)
  %22 = extractvalue { i32*, i32*, i64 } %9, 1
  %23 = load i32, i32* %22, align 4
  %24 = add i32 %23, 1
  %25 = extractvalue { i32*, i32*, i64 } %9, 1
  store i32 %24, i32* %25, align 4
  br label %15

26:                                               ; preds = %15
  call void @__quantum__rt__qubit_release_array(%Array* %11)
  ret i32 0
}

define i32 @while(%qreg* %0) {
  call void @__quantum__rt__set_external_qreg(%qreg* %0)
  %2 = call i32 @__internal_mlir_while()
  call void @__quantum__rt__finalize()
  ret i32 %2
}

!llvm.dbg.cu = !{!0}
!llvm.module.flags = !{!2}

attributes #0 = { "entry_point" }

!0 = distinct !DICompileUnit(language: DW_LANG_C, file: !1, producer: "mlir", isOptimized: true, runtimeVersion: 0, emissionKind: FullDebug)
!1 = !DIFile(filename: "LLVMDialectModule", directory: "/")
!2 = !{i32 2, !"Debug Info Version", i32 3}
